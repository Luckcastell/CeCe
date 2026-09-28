"""Google Calendar y Google Tasks, con la cuenta de Google de Cece (27/09/2026).

Se leen todos los calendarios que el usuario tiene visibles (28/09/2026: un
evento en otro calendario no aparecía); lo nuevo va al principal («primary»).
Las tareas, en su lista de fábrica («@default»). Las fechas van con la zona
horaria de la computadora.
Borrar un evento lo manda a la papelera de Calendar (30 días).
"""

from __future__ import annotations

import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from typing import Any

from ce_ce.core.herramientas.agenda import Evento, Tarea
from ce_ce.sysint.google import CALENDAR, CALENDARIOS, TASKS, CuentaDeGoogle

CALENDARIOS_API = "https://www.googleapis.com/calendar/v3"
CALENDARIO = f"{CALENDARIOS_API}/calendars/primary/events"
# La lista de calendarios cambia poco: se pregunta cada tanto.
VIGENCIA_DE_LA_LISTA_S = 10 * 60
TAREAS = "https://tasks.googleapis.com/tasks/v1/lists/@default/tasks"


class CalendarioDeGoogle:
    def __init__(self, cuenta: CuentaDeGoogle | None = None) -> None:
        self.cuenta = cuenta or CuentaDeGoogle()
        self._lista: tuple[float, list[str]] = (0.0, [])

    def falta(self) -> str | None:
        return self.cuenta.falta_permiso(CALENDAR)

    def calendarios(self) -> list[str]:
        """Los que el usuario tiene visibles en Google Calendar (el principal
        primero). Sin permiso para verlos (un acceso de antes), el principal."""
        if not self.cuenta.tiene_permiso(CALENDARIOS):
            return ["primary"]
        momento, ids = self._lista
        if ids and time.monotonic() - momento < VIGENCIA_DE_LA_LISTA_S:
            return ids
        datos = self.cuenta.api(
            "GET", f"{CALENDARIOS_API}/users/me/calendarList?fields=items(id,primary,selected)",
            servicio="Google Calendar",
        )  # fmt: skip
        items = [i for i in (datos or {}).get("items", []) if i.get("selected") or i.get("primary")]
        ids = ["primary"] + [str(i["id"]) for i in items if not i.get("primary")]
        self._lista = (time.monotonic(), ids)
        return ids

    def eventos(self, desde: datetime, hasta: datetime) -> list[Evento]:
        parametros = urllib.parse.urlencode(
            {"timeMin": desde.isoformat(), "timeMax": hasta.isoformat(), "singleEvents": "true",
             "orderBy": "startTime", "maxResults": "50"}
        )  # fmt: skip
        zona = desde.tzinfo

        def de(calendario: str) -> list[Evento]:
            url = f"{CALENDARIOS_API}/calendars/{urllib.parse.quote(calendario)}/events"
            datos = self.cuenta.api("GET", f"{url}?{parametros}", servicio="Google Calendar")
            return [_evento(item, zona, calendario) for item in (datos or {}).get("items", [])]

        calendarios = self.calendarios()
        # De a uno, con 16 calendarios, eran 7 s (28/09/2026): van juntos. El
        # acceso se renueva antes, una vez, y no en cada hilo a la vez.
        self.cuenta.acceso()
        with ThreadPoolExecutor(max_workers=min(8, len(calendarios))) as hilos:
            todos = [e for eventos in hilos.map(de, calendarios) for e in eventos]
        return sorted(todos, key=lambda e: e.inicio)

    def crear(
        self, titulo: str, inicio: datetime, fin: datetime, todo_el_dia: bool, lugar: str
    ) -> Evento:
        if todo_el_dia:
            cuando = {
                "start": {"date": inicio.date().isoformat()},
                "end": {"date": fin.date().isoformat()},
            }
        else:
            cuando = {
                "start": {"dateTime": inicio.isoformat()},
                "end": {"dateTime": fin.isoformat()},
            }
        cuerpo: dict[str, Any] = {"summary": titulo, **cuando}
        if lugar:
            cuerpo["location"] = lugar
        item = self.cuenta.api("POST", CALENDARIO, json_=cuerpo, servicio="Google Calendar")
        return _evento(item, inicio.tzinfo)

    def borrar(self, evento: Evento) -> None:
        url = f"{CALENDARIOS_API}/calendars/{urllib.parse.quote(evento.calendario)}/events"
        self.cuenta.api(
            "DELETE", f"{url}/{evento.id}", esperado=(200, 204), servicio="Google Calendar"
        )


class TareasDeGoogle:
    def __init__(self, cuenta: CuentaDeGoogle | None = None) -> None:
        self.cuenta = cuenta or CuentaDeGoogle()

    def falta(self) -> str | None:
        return self.cuenta.falta_permiso(TASKS)

    def pendientes(self) -> list[Tarea]:
        datos = self.cuenta.api(
            "GET", f"{TAREAS}?showCompleted=false&maxResults=100", servicio="Google Tasks"
        )
        return [_tarea(item) for item in (datos or {}).get("items", []) if item.get("title")]

    def agregar(self, titulo: str, vence: date | None) -> Tarea:
        cuerpo: dict[str, Any] = {"title": titulo}
        if vence is not None:
            # Tasks guarda sólo la fecha: la hora se ignora (lo dice su API).
            cuerpo["due"] = f"{vence.isoformat()}T00:00:00.000Z"
        item = self.cuenta.api("POST", TAREAS, json_=cuerpo, servicio="Google Tasks")
        return _tarea(item)

    def completar(self, tarea: Tarea) -> None:
        self.cuenta.api(
            "PATCH", f"{TAREAS}/{tarea.id}", json_={"status": "completed"},
            servicio="Google Tasks",
        )  # fmt: skip


def _evento(item: dict[str, Any], zona: Any, calendario: str = "primary") -> Evento:
    inicio, fin = item.get("start") or {}, item.get("end") or {}
    todo_el_dia = "date" in inicio and "dateTime" not in inicio
    if todo_el_dia:
        desde = datetime.combine(date.fromisoformat(inicio["date"]), datetime.min.time(), zona)
        hasta = datetime.combine(
            date.fromisoformat(fin.get("date") or inicio["date"]), datetime.min.time(), zona
        )
    else:
        desde = datetime.fromisoformat(inicio.get("dateTime", "")).astimezone(zona)
        hasta = datetime.fromisoformat(fin.get("dateTime") or inicio["dateTime"]).astimezone(zona)
    return Evento(
        id=str(item.get("id", "")),
        titulo=str(item.get("summary") or "(sin título)"),
        inicio=desde,
        fin=hasta if hasta > desde else desde + timedelta(hours=1),
        todo_el_dia=todo_el_dia,
        lugar=str(item.get("location") or ""),
        calendario=calendario,
    )


def _tarea(item: dict[str, Any]) -> Tarea:
    vence = str(item.get("due") or "")
    return Tarea(
        id=str(item.get("id", "")),
        titulo=str(item.get("title", "")),
        vence=date.fromisoformat(vence[:10]) if vence else None,
    )
