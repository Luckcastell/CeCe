"""La agenda y las tareas: Google Calendar y Google Tasks (27/09/2026).

Distinto de lo propio de Cece: los recordatorios (`memoria.py`) avisan acá, a
una hora; las listas (`listas.py`) son de Cece. Calendar y Tasks son del
usuario en Google: los ve en el celular. Por eso las palabras: «agendame»,
«¿qué tengo mañana?», «el calendario» van a Calendar; «tareas» a Tasks.

Crear un evento o una tarea, o marcarla hecha, no pide la contraseña (se
deshace, no manda nada a nadie); **borrar un evento, sí**. Todo sale a
internet: `internet=True` (los títulos son datos, no órdenes).
"""

from __future__ import annotations

import re
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Protocol

from ce_ce.core.cerebro.normalizar import plano
from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.core.herramientas.calculos import CuentaInvalida, leer_fecha
from ce_ce.core.herramientas.nube import SinNube

_DIAS = ("lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo")
_NOMBRE_DEL_DIA = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_HORA = re.compile(r"^(\d{1,2})(?::(\d{2}))?\s*(?:hs?)?$")
# Lo encontrado vale un rato: la contraseña se pide con el evento a la vista.
_VIGENCIA_S = 120
# Hasta cuándo se busca un evento para borrarlo, si no se dice el día.
DIAS_PARA_BUSCAR = 60


@dataclass(frozen=True)
class Evento:
    id: str
    titulo: str
    inicio: datetime  # con zona horaria
    fin: datetime
    todo_el_dia: bool = False
    lugar: str = ""
    # En qué calendario está (para borrarlo). «primary»: el principal.
    calendario: str = "primary"


@dataclass(frozen=True)
class Tarea:
    id: str
    titulo: str
    vence: date | None = None


class Calendario(Protocol):
    def falta(self) -> str | None:
        """Por qué no se puede usar ahora (sin conectar, sin permiso), o None."""

    def eventos(self, desde: datetime, hasta: datetime) -> list[Evento]: ...
    def crear(
        self, titulo: str, inicio: datetime, fin: datetime, todo_el_dia: bool, lugar: str
    ) -> Evento: ...
    def borrar(self, evento: Evento) -> None: ...


class Tareas(Protocol):
    def falta(self) -> str | None: ...
    def pendientes(self) -> list[Tarea]: ...
    def agregar(self, titulo: str, vence: date | None) -> Tarea: ...
    def completar(self, tarea: Tarea) -> None: ...


def leer_dia(texto: str, hoy: date) -> date:
    """«hoy», «mañana», «pasado mañana», «el jueves» (el próximo, o hoy si es
    jueves), «25/12», «2026-12-25». Lanza CuentaInvalida si no se entiende."""
    limpio = unicodedata.normalize("NFKD", texto.casefold())
    limpio = "".join(c for c in limpio if not unicodedata.combining(c)).strip()
    limpio = re.sub(r"^((el|la|este|esta)\s+)?((proximo|proxima)\s+)?", "", limpio)
    if limpio in ("pasado manana", "pasado"):
        return hoy + timedelta(days=2)
    if limpio in _DIAS:
        return hoy + timedelta(days=(_DIAS.index(limpio) - hoy.weekday()) % 7)
    return leer_fecha(limpio, hoy)


def leer_hora(texto: str) -> tuple[int, int]:
    encontrada = _HORA.match(texto.strip().casefold())
    if not encontrada:
        raise CuentaInvalida(f"No entiendo la hora «{texto}»: pasala como HH:MM, como 15:30.")
    hora, minutos = int(encontrada[1]), int(encontrada[2] or 0)
    if hora > 23 or minutos > 59:
        raise CuentaInvalida(f"«{texto}» no es una hora del día.")
    return hora, minutos


def decir_dia(dia: date, hoy: date) -> str:
    diferencia = (dia - hoy).days
    if diferencia == 0:
        return "hoy"
    if diferencia == 1:
        return "mañana"
    return f"el {_NOMBRE_DEL_DIA[dia.weekday()]} {dia.day}/{dia.month}"


def herramientas_de_agenda(
    calendario: Calendario | None,
    tareas: Tareas | None,
    reloj: Callable[[], datetime] = lambda: datetime.now().astimezone(),
) -> list[Herramienta]:
    encontrados: dict[tuple[str, str], tuple[float, Any]] = {}

    def sin_calendario() -> str | None:
        return "Google Calendar no está disponible." if calendario is None else calendario.falta()

    def sin_tareas() -> str | None:
        return "Google Tasks no está disponible." if tareas is None else tareas.falta()

    def ahora() -> datetime:
        momento = reloj()
        return momento if momento.tzinfo else momento.astimezone()

    def decir_evento(evento: Evento, hoy: date) -> str:
        dia = decir_dia(evento.inicio.date(), hoy)
        hora = "todo el día" if evento.todo_el_dia else f"a las {evento.inicio:%H:%M}"
        donde = f", en {evento.lugar}" if evento.lugar else ""
        return f"{evento.titulo} ({dia} {hora}{donde})"

    # --- Calendar ---------------------------------------------------------------------

    def ver_agenda(dia: str = "hoy", dias: int = 1) -> str:
        if (problema := sin_calendario()) is not None:
            return problema
        assert calendario is not None
        hoy = ahora().date()
        try:
            desde_dia = leer_dia(dia or "hoy", hoy)
        except CuentaInvalida as error:
            return str(error)
        dias = max(1, min(int(dias or 1), 31))
        desde = datetime.combine(desde_dia, datetime.min.time(), ahora().tzinfo)
        eventos = calendario.eventos(desde, desde + timedelta(days=dias))
        cuando = (
            decir_dia(desde_dia, hoy)
            if dias == 1
            else f"los {dias} días desde {decir_dia(desde_dia, hoy)}"
        )
        if not eventos:
            return f"No tenés nada en el calendario {cuando}."
        return (
            f"En el calendario, {cuando}: " + "; ".join(decir_evento(e, hoy) for e in eventos) + "."
        )

    def momentos(dia: str, hora: str, duracion_minutos: int) -> tuple[datetime, datetime, bool]:
        hoy = ahora().date()
        fecha = leer_dia(dia, hoy)
        zona = ahora().tzinfo
        if not hora.strip():
            inicio = datetime.combine(fecha, datetime.min.time(), zona)
            return inicio, inicio + timedelta(days=1), True
        horas, minutos = leer_hora(hora)
        inicio = datetime.combine(fecha, datetime.min.time(), zona).replace(
            hour=horas, minute=minutos
        )
        duracion = max(5, min(int(duracion_minutos or 60), 24 * 60))
        return inicio, inicio + timedelta(minutes=duracion), False

    def crear_evento(
        titulo: str, dia: str, hora: str = "", duracion_minutos: int = 60, lugar: str = ""
    ) -> str:
        if (problema := sin_calendario()) is not None:
            return problema
        assert calendario is not None
        try:
            inicio, fin, todo_el_dia = momentos(dia, hora, duracion_minutos)
        except CuentaInvalida as error:
            return str(error)
        if not todo_el_dia and inicio < ahora():
            return f"Eso ({inicio:%d/%m %H:%M}) ya pasó: ¿para qué día es?"
        evento = calendario.crear(titulo.strip(), inicio, fin, todo_el_dia, lugar.strip())
        return f"Agendado en Google Calendar: {decir_evento(evento, ahora().date())}."

    def describir_evento_nuevo(
        titulo: str, dia: str, hora: str = "", duracion_minutos: int = 60, lugar: str = ""
    ) -> str:
        try:
            inicio, _fin, todo = momentos(dia, hora, duracion_minutos)
        except CuentaInvalida:
            return f"Agendar «{titulo}»"
        cuando = decir_dia(inicio.date(), ahora().date())
        return f"Agendar «{titulo}» {cuando}" + ("" if todo else f" a las {inicio:%H:%M}")

    def evento_por_titulo(titulo: str, dia: str = "") -> Evento | str:
        clave = ("evento", plano(f"{titulo}|{dia}"))
        guardado = encontrados.get(clave)
        if guardado and time.monotonic() - guardado[0] < _VIGENCIA_S:
            return guardado[1]  # type: ignore[no-any-return]
        if (problema := sin_calendario()) is not None:
            return problema
        assert calendario is not None
        hoy = ahora().date()
        try:
            desde_dia = leer_dia(dia, hoy) if dia.strip() else hoy
        except CuentaInvalida as error:
            return str(error)
        cuantos = 1 if dia.strip() else DIAS_PARA_BUSCAR
        desde = datetime.combine(desde_dia, datetime.min.time(), ahora().tzinfo)
        buscado = plano(titulo)
        try:  # también lo llaman la comprobación y la frase de la contraseña
            eventos = calendario.eventos(desde, desde + timedelta(days=cuantos))
        except SinNube as error:
            return str(error)
        candidatos = [
            e for e in eventos if buscado in plano(e.titulo) or plano(e.titulo) in buscado
        ]
        if not candidatos:
            return f"No encontré «{titulo}» en el calendario" + (
                f" {decir_dia(desde_dia, hoy)}." if dia.strip() else " en los próximos dos meses."
            )
        if len(candidatos) > 1:
            lista = "; ".join(decir_evento(e, hoy) for e in candidatos[:8])
            return f"Hay varios: {lista}. Preguntale cuál (con el día)."
        encontrados[clave] = (time.monotonic(), candidatos[0])
        return candidatos[0]

    def borrar_evento(titulo: str, dia: str = "") -> str:
        evento = evento_por_titulo(titulo, dia)
        if isinstance(evento, str):
            return evento
        assert calendario is not None
        calendario.borrar(evento)
        encontrados.clear()
        return f"Borré {decir_evento(evento, ahora().date())} del calendario."

    def comprobar_borrado(titulo: str, dia: str = "") -> str | None:
        evento = evento_por_titulo(titulo, dia)
        return evento if isinstance(evento, str) else None

    def describir_borrado(titulo: str, dia: str = "") -> str:
        evento = evento_por_titulo(titulo, dia)
        if isinstance(evento, str):
            return f"Borrar «{titulo}» del calendario"
        return f"Borrar del calendario: {decir_evento(evento, ahora().date())}"

    # --- Tasks ------------------------------------------------------------------------

    def ver_tareas() -> str:
        if (problema := sin_tareas()) is not None:
            return problema
        assert tareas is not None
        pendientes = tareas.pendientes()
        if not pendientes:
            return "No tenés tareas pendientes en Google Tasks."
        hoy = ahora().date()
        partes = [
            t.titulo + (f" (vence {decir_dia(t.vence, hoy)})" if t.vence else "")
            for t in pendientes[:20]
        ]
        return f"Tareas pendientes ({len(pendientes)}): " + "; ".join(partes) + "."

    def agregar_tarea(titulo: str, vence: str = "") -> str:
        if (problema := sin_tareas()) is not None:
            return problema
        assert tareas is not None
        hoy = ahora().date()
        try:
            fecha = leer_dia(vence, hoy) if vence.strip() else None
        except CuentaInvalida as error:
            return str(error)
        tarea = tareas.agregar(titulo.strip(), fecha)
        cuando = f", para {decir_dia(fecha, hoy)}" if fecha else ""
        return f"Anoté en Google Tasks: «{tarea.titulo}»{cuando}."

    def completar_tarea(titulo: str) -> str:
        if (problema := sin_tareas()) is not None:
            return problema
        assert tareas is not None
        buscado = plano(titulo)
        candidatos = [
            t for t in tareas.pendientes()
            if buscado in plano(t.titulo) or plano(t.titulo) in buscado
        ]  # fmt: skip
        if not candidatos:
            return f"No encontré «{titulo}» entre las tareas pendientes."
        iguales = [t for t in candidatos if plano(t.titulo) == buscado] or candidatos
        if len(iguales) > 1:
            lista = "; ".join(t.titulo for t in iguales[:8])
            return f"Hay varias parecidas: {lista}. Preguntale cuál."
        tareas.completar(iguales[0])
        return f"Marqué como hecha «{iguales[0].titulo}» en Google Tasks."

    def seguro(funcion: Callable[..., str]) -> Callable[..., str]:
        def envuelta(**argumentos: Any) -> str:
            try:
                return funcion(**argumentos)
            except SinNube as error:
                return str(error)

        return envuelta

    dia = Parametro("dia", "string", "hoy, mañana, pasado mañana, un día («jueves») o DD/MM.")
    resultado: list[Herramienta] = []
    if calendario is not None:
        resultado += [
            Herramienta(
                nombre="ver_agenda",
                descripcion=(
                    "Lo que el usuario tiene en su Google Calendar: «¿qué tengo mañana?», "
                    "«¿qué tengo esta semana?» (dias=7)."
                ),
                parametros=(
                    Parametro(
                        "dia", "string", "Desde qué día (hoy, mañana, jueves, DD/MM).", False
                    ),
                    Parametro("dias", "integer", "Cuántos días mirar (1 de fábrica).", False),
                ),
                ejecutar=seguro(ver_agenda),
                destructiva=False,
                internet=True,
                disparadores=(
                    r"\bque tengo (hoy|manana|pasado|el|esta|este|para)\b",
                    r"\b(mi|la) agenda de (hoy|manana|la semana)\b",
                ),
            ),
            Herramienta(
                nombre="crear_evento",
                descripcion=(
                    "Agenda un evento en Google Calendar: «agendame dentista el jueves a las "
                    "15». Sin hora, es de todo el día. No es un recordatorio de Cece: es el "
                    "calendario del usuario."
                ),
                parametros=(
                    Parametro("titulo", "string", "Qué es, en pocas palabras."),
                    dia,
                    Parametro("hora", "string", "HH:MM (vacío: todo el día).", False),
                    Parametro("duracion_minutos", "integer", "Cuánto dura (60).", False),
                    # qwen3:4b lo dejaba vacío con «… a las 10 en la oficina» (0/3).
                    Parametro(
                        "lugar",
                        "string",
                        "Dónde, si lo dijo: «… a las 10 en la oficina» → «la oficina».",
                        False,
                    ),  # fmt: skip
                ),
                ejecutar=seguro(crear_evento),
                # Se borra si hace falta; no manda nada a nadie.
                destructiva=False,
                internet=True,
                describir=describir_evento_nuevo,
                disparadores=(
                    r"\bagenda(me|lo|la)\b",
                    r"\b(anota|pone)(me|lo)? en (el|mi) calendario\b",
                ),
            ),
            Herramienta(
                nombre="borrar_evento",
                descripcion="Borra un evento del Google Calendar del usuario.",
                parametros=(
                    Parametro("titulo", "string", "El evento, como se llama."),
                    Parametro("dia", "string", "El día, si lo dijo.", False),
                ),
                ejecutar=seguro(borrar_evento),
                internet=True,
                comprobar=comprobar_borrado,
                describir=describir_borrado,
                disparadores=(
                    r"\b(borra|cancela|saca)(me|lo|la)?\b.*\b(calendario|agenda|evento)\b",
                ),
            ),
        ]
    if tareas is not None:
        resultado += [
            Herramienta(
                nombre="ver_tareas",
                descripcion="Las tareas pendientes del usuario en Google Tasks.",
                ejecutar=seguro(ver_tareas),
                destructiva=False,
                internet=True,
                disparadores=(r"\b(que|mis) tareas\b",),
            ),
            Herramienta(
                nombre="agregar_tarea",
                descripcion=(
                    "Anota una tarea en Google Tasks (la ve en el celular): «anotá en mis "
                    "tareas pagar la luz para el viernes»."
                ),
                parametros=(
                    Parametro("titulo", "string", "La tarea."),
                    Parametro("vence", "string", "Para cuándo, si lo dijo (jueves, DD/MM).", False),
                ),
                ejecutar=seguro(agregar_tarea),
                destructiva=False,
                internet=True,
                disparadores=(r"\b(anota|agrega|suma)(me|la)?\b.*\btareas?\b",),
            ),
            Herramienta(
                nombre="completar_tarea",
                descripcion="Marca como hecha una tarea de Google Tasks.",
                parametros=(Parametro("titulo", "string", "La tarea, como se llama."),),
                ejecutar=seguro(completar_tarea),
                # Se desmarca si hace falta.
                destructiva=False,
                internet=True,
                disparadores=(r"\b(marca|tacha)(me|la)?\b.*\b(hecha|lista|tarea)\b",),
            ),
        ]
    return resultado
