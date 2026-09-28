"""Google Calendar y Tasks: las herramientas (core/herramientas/agenda.py) y el
cliente (sysint/google_agenda.py), con servicios de mentira."""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ce_ce.core.herramientas.agenda import Evento, Tarea, herramientas_de_agenda, leer_dia
from ce_ce.core.herramientas.base import Herramienta
from ce_ce.sysint import oauth
from ce_ce.sysint.google import PERMISOS, CuentaDeGoogle
from ce_ce.sysint.google_agenda import CalendarioDeGoogle, TareasDeGoogle

ARG = timezone(timedelta(hours=-3))
# Lunes 28/09/2026, 10:00 en Argentina.
AHORA = datetime(2026, 9, 28, 10, 0, tzinfo=ARG)


def a_las(dia: int, hora: int) -> datetime:
    return datetime(2026, 9, dia, hora, 0, tzinfo=ARG)


class CalendarioDeMentira:
    def __init__(self) -> None:
        self.eventos_ = [
            Evento("e1", "Dentista", a_las(28, 15), a_las(28, 16), lugar="Av. Rivadavia 123"),
            Evento("e2", "Reunión de equipo", a_las(30, 9), a_las(30, 10)),
            Evento("e3", "Cumple de Lucía", a_las(30, 0), a_las(30, 0) + timedelta(days=1), True),
        ]
        self.hecho: list[Any] = []

    def falta(self) -> str | None:
        return None

    def eventos(self, desde: datetime, hasta: datetime) -> list[Evento]:
        return [e for e in self.eventos_ if desde <= e.inicio < hasta]

    def crear(
        self, titulo: str, inicio: datetime, fin: datetime, todo_el_dia: bool, lugar: str
    ) -> Evento:
        self.hecho.append(("crear", titulo, inicio, fin, todo_el_dia, lugar))
        return Evento("n", titulo, inicio, fin, todo_el_dia, lugar)

    def borrar(self, evento: Evento) -> None:
        self.hecho.append(("borrar", evento.id))


class TareasDeMentira:
    def __init__(self) -> None:
        self.lista = [
            Tarea("t1", "Pagar la luz", date(2026, 10, 2)),
            Tarea("t2", "Llamar al plomero"),
        ]
        self.hecho: list[Any] = []

    def falta(self) -> str | None:
        return None

    def pendientes(self) -> list[Tarea]:
        return list(self.lista)

    def agregar(self, titulo: str, vence: date | None) -> Tarea:
        self.hecho.append(("agregar", titulo, vence))
        return Tarea("n", titulo, vence)

    def completar(self, tarea: Tarea) -> None:
        self.hecho.append(("completar", tarea.id))


def armar(calendario: Any = None, tareas: Any = None) -> dict[str, Herramienta]:
    herramientas = herramientas_de_agenda(calendario, tareas, reloj=lambda: AHORA)
    return {h.nombre: h for h in herramientas}


def test_los_dias_como_se_dicen() -> None:
    lunes = date(2026, 9, 28)
    assert leer_dia("hoy", lunes) == lunes
    assert leer_dia("mañana", lunes) == date(2026, 9, 29)
    assert leer_dia("pasado mañana", lunes) == date(2026, 9, 30)
    assert leer_dia("el jueves", lunes) == date(2026, 10, 1)
    assert leer_dia("miércoles", lunes) == date(2026, 9, 30)
    assert leer_dia("lunes", lunes) == lunes  # hoy es lunes: hoy
    assert leer_dia("el próximo viernes", lunes) == date(2026, 10, 2)
    assert leer_dia("25/12", lunes) == date(2026, 12, 25)


def test_ver_la_agenda_de_hoy_y_de_la_semana() -> None:
    h = armar(CalendarioDeMentira())
    hoy = h["ver_agenda"].ejecutar()
    assert "Dentista (hoy a las 15:00, en Av. Rivadavia 123)" in hoy
    assert "Reunión" not in hoy
    semana = h["ver_agenda"].ejecutar(dia="hoy", dias=7)
    assert "Reunión de equipo (el miércoles 30/9 a las 09:00)" in semana
    assert "Cumple de Lucía (el miércoles 30/9 todo el día)" in semana
    assert "No tenés nada" in h["ver_agenda"].ejecutar(dia="mañana")


def test_agendar_con_hora_sin_hora_y_no_en_el_pasado() -> None:
    calendario = CalendarioDeMentira()
    h = armar(calendario)
    crear = h["crear_evento"]
    assert not crear.destructiva  # se borra si hace falta: sin contraseña
    respuesta = crear.ejecutar(titulo="Dentista", dia="jueves", hora="15", lugar="Consultorio")
    assert "Agendado en Google Calendar: Dentista (el jueves 1/10 a las 15:00, en Consultorio)" in (
        respuesta
    )
    _, _, inicio, fin, todo, _ = calendario.hecho[0]
    assert inicio == datetime(2026, 10, 1, 15, 0, tzinfo=ARG) and fin - inicio == timedelta(hours=1)
    assert not todo
    crear.ejecutar(titulo="Feriado", dia="12/10")
    assert calendario.hecho[1][4] is True  # sin hora: todo el día
    assert "ya pasó" in crear.ejecutar(titulo="Algo", dia="hoy", hora="8:00")
    assert "No entiendo la hora" in crear.ejecutar(titulo="Algo", dia="hoy", hora="a la tarde")
    assert crear.describir_accion({"titulo": "Dentista", "dia": "jueves", "hora": "15:30"}) == (
        "Agendar «Dentista» el jueves 1/10 a las 15:30"
    )


def test_borrar_un_evento_pide_contrasena_y_pregunta_si_hay_varios() -> None:
    calendario = CalendarioDeMentira()
    calendario.eventos_.append(Evento("e4", "Dentista", a_las(30, 11), a_las(30, 12)))
    h = armar(calendario)
    borrar = h["borrar_evento"]
    assert borrar.destructiva
    assert borrar.comprobar is not None
    assert "Hay varios" in (borrar.comprobar(titulo="dentista") or "")
    assert borrar.comprobar(titulo="dentista", dia="hoy") is None
    assert borrar.describir_accion({"titulo": "dentista", "dia": "hoy"}) == (
        "Borrar del calendario: Dentista (hoy a las 15:00, en Av. Rivadavia 123)"
    )
    borrar.ejecutar(titulo="dentista", dia="hoy")
    assert calendario.hecho == [("borrar", "e1")]
    assert "No encontré" in (borrar.comprobar(titulo="cine") or "")


def test_las_tareas_de_google() -> None:
    tareas = TareasDeMentira()
    h = armar(tareas=tareas)
    assert set(h) == {"ver_tareas", "agregar_tarea", "completar_tarea"}
    vista = h["ver_tareas"].ejecutar()
    assert "Pagar la luz (vence el viernes 2/10)" in vista and "Llamar al plomero" in vista
    assert "para el viernes 2/10" in h["agregar_tarea"].ejecutar(
        titulo="Comprar pan", vence="viernes"
    )
    assert tareas.hecho[0] == ("agregar", "Comprar pan", date(2026, 10, 2))
    assert "Marqué como hecha «Pagar la luz»" in h["completar_tarea"].ejecutar(titulo="la luz")
    assert "No encontré" in h["completar_tarea"].ejecutar(titulo="lavar el auto")


# --- El cliente de Google ------------------------------------------------------------


class Google:
    def __init__(self, respuestas: dict[tuple[str, str], tuple[int, Any]]) -> None:
        self.respuestas = respuestas
        self.pedidos: list[tuple[str, str, dict[str, Any]]] = []

    def __call__(self, metodo: str, url: str, **kw: Any) -> tuple[int, Any]:
        self.pedidos.append((metodo, url, kw))
        for (m, parte), respuesta in self.respuestas.items():
            if m == metodo and parte in url:
                return respuesta
        return 404, {"error": {"message": "no"}}


def cuenta(tmp_path: Path, google: Google, permisos: str = " ".join(PERMISOS)) -> CuentaDeGoogle:
    archivo = tmp_path / "google.json"
    oauth.guardar(
        archivo,
        {"access_token": "a", "vence": time.time() + 3600, "cuenta": "x", "scope": permisos},
    )
    return CuentaDeGoogle(pedir=google, archivo=lambda: archivo)


def test_el_calendario_de_google(tmp_path: Path) -> None:
    google = Google(
        {
            # Tres calendarios: el principal, uno visible y uno oculto (28/09/2026:
            # un evento del jueves estaba en otro calendario y «no existía»).
            ("GET", "/users/me/calendarList"): (200, {"items": [
                {"id": "yo@gmail.com", "primary": True, "selected": True},
                {"id": "facu@group.calendar.google.com", "selected": True},
                {"id": "oculto@group.calendar.google.com", "selected": False},
            ]}),
            ("GET", "/calendars/facu%40group.calendar.google.com/events?"): (200, {"items": [
                {"id": "c", "summary": "Parcial",
                 "start": {"dateTime": "2026-10-01T18:00:00-03:00"},
                 "end": {"dateTime": "2026-10-01T20:00:00-03:00"}}]}),
            ("GET", "/calendars/primary/events?"): (200, {"items": [
                {"id": "a", "summary": "Dentista", "location": "Av. X",
                 "start": {"dateTime": "2026-09-28T15:00:00-03:00"},
                 "end": {"dateTime": "2026-09-28T16:00:00-03:00"}},
                {"id": "b", "summary": "Feriado", "start": {"date": "2026-10-12"},
                 "end": {"date": "2026-10-13"}},
            ]}),
            ("POST", "/calendars/primary/events"): (200, {
                "id": "n", "summary": "Cine", "start": {"dateTime": "2026-10-01T20:00:00-03:00"},
                "end": {"dateTime": "2026-10-01T22:00:00-03:00"}}),
            ("DELETE", "/calendars/primary/events/a"): (204, None),
            ("DELETE", "/calendars/facu%40group.calendar.google.com/events/c"): (204, None),
        }
    )  # fmt: skip
    calendario = CalendarioDeGoogle(cuenta(tmp_path, google))
    assert calendario.falta() is None
    dentista, parcial, feriado = calendario.eventos(a_las(28, 0), a_las(28, 0) + timedelta(days=30))
    assert dentista.inicio == a_las(28, 15) and dentista.lugar == "Av. X"
    assert parcial.titulo == "Parcial" and parcial.calendario == "facu@group.calendar.google.com"
    assert feriado.todo_el_dia and feriado.inicio.date() == date(2026, 10, 12)
    consultados = [url for m, url, _ in google.pedidos if "/events?" in url]
    assert len(consultados) == 2 and not any("oculto" in url for url in consultados)
    assert all("singleEvents=true" in url for url in consultados)  # las repeticiones, una a una
    calendario.borrar(parcial)  # del calendario donde está
    assert google.pedidos[-1][1].endswith("/calendars/facu%40group.calendar.google.com/events/c")
    inicio = datetime(2026, 10, 1, 20, 0, tzinfo=ARG)
    calendario.crear("Cine", inicio, inicio + timedelta(hours=2), False, "")
    assert google.pedidos[-1][2]["json_"] == {
        "summary": "Cine",
        "start": {"dateTime": "2026-10-01T20:00:00-03:00"},
        "end": {"dateTime": "2026-10-01T22:00:00-03:00"},
    }
    calendario.borrar(dentista)


def test_las_tareas_de_google_y_sin_permiso_lo_dice(tmp_path: Path) -> None:
    google = Google(
        {
            ("GET", "/lists/@default/tasks?"): (200, {"items": [
                {"id": "t", "title": "Pagar la luz", "due": "2026-10-02T00:00:00.000Z"}]}),
            ("POST", "/lists/@default/tasks"): (200, {"id": "n", "title": "Pan"}),
            ("PATCH", "/tasks/t"): (200, {}),
        }
    )  # fmt: skip
    tareas = TareasDeGoogle(cuenta(tmp_path, google))
    [luz] = tareas.pendientes()
    assert luz == Tarea("t", "Pagar la luz", date(2026, 10, 2))
    tareas.agregar("Pan", date(2026, 10, 3))
    assert google.pedidos[-1][2]["json_"] == {"title": "Pan", "due": "2026-10-03T00:00:00.000Z"}
    tareas.completar(luz)
    assert google.pedidos[-1][2]["json_"] == {"status": "completed"}
    # Un acceso de antes, sólo de Drive: hay que reconectar.
    viejo = TareasDeGoogle(
        cuenta(tmp_path, google, permisos="https://www.googleapis.com/auth/drive")
    )
    assert "Reconectar" in (viejo.falta() or "")
    h = {x.nombre: x for x in herramientas_de_agenda(None, viejo)}
    assert "Reconectar" in h["ver_tareas"].ejecutar()


def test_con_la_api_sin_habilitar_lo_dice_en_castellano(tmp_path: Path) -> None:
    ingles = (
        "Google Calendar API has not been used in project 123 before or it is disabled. "
        "Enable it by visiting https://console.developers.google.com/apis/api/"
        "calendar-json.googleapis.com/overview?project=123 then retry."
    )
    google = Google({("GET", "/events?"): (403, {"error": {"message": ingles}})})
    # Un acceso sin la lista de calendarios: mira sólo el principal.
    sin_lista = " ".join(p for p in PERMISOS if "calendarlist" not in p)
    calendario = CalendarioDeGoogle(cuenta(tmp_path, google, permisos=sin_lista))
    h = {x.nombre: x for x in herramientas_de_agenda(calendario, None)}
    respuesta = h["ver_agenda"].ejecutar()
    assert respuesta.startswith("La API de Google Calendar no está habilitada")
    assert "calendar-json.googleapis.com/overview?project=123" in respuesta
    # Y la frase de la contraseña no se cae: muestra el pedido a secas.
    assert h["borrar_evento"].describir_accion({"titulo": "dentista"}) == (
        "Borrar «dentista» del calendario"
    )


def test_reconectar_solo_cuando_hace_falta(tmp_path: Path) -> None:
    archivo = tmp_path / "google.json"

    def con(**datos: Any) -> CuentaDeGoogle:
        oauth.guardar(archivo, {"access_token": "a", "vence": time.time() + 3600, **datos})
        return CuentaDeGoogle(pedir=Google({}), archivo=lambda: archivo)

    todos = " ".join(PERMISOS)
    assert not con(scope=todos, conectada_el=time.time()).necesita_reconectar()
    assert con(scope="https://www.googleapis.com/auth/drive").necesita_reconectar()  # falta permiso
    hace_6_dias = time.time() - 6 * 24 * 3600 - 60
    assert con(scope=todos, conectada_el=hace_6_dias).necesita_reconectar()  # vence mañana
    assert not con(scope=todos, conectada_el=hace_6_dias).necesita_reconectar(en_prueba=False)
    assert con(scope=todos, conectada_el=time.time(), vencida=True).necesita_reconectar()
    archivo.unlink()
    assert not CuentaDeGoogle(pedir=Google({}), archivo=lambda: archivo).necesita_reconectar()
