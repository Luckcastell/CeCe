"""Controlar lo que suena (Spotify, el navegador, Rhythmbox…) por MPRIS.

MPRIS es la interfaz de D-Bus que publican casi todos los reproductores de
Linux; es lo que usa `playerctl`, que no viene instalado: se habla directo.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

_PREFIJO = "org.mpris.MediaPlayer2."
_RUTA = "/org/mpris/MediaPlayer2"
_REPRODUCTOR = "org.mpris.MediaPlayer2.Player"


class SinReproductor(Exception):
    pass


@dataclass(frozen=True)
class Sonando:
    reproductor: str
    estado: str  # Playing, Paused, Stopped
    titulo: str
    artista: str


def _bus() -> Any:
    from gi.repository import Gio

    return Gio.bus_get_sync(Gio.BusType.SESSION, None)


def reproductores() -> list[str]:
    from gi.repository import Gio

    nombres = _bus().call_sync(
        "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames",
        None, None, Gio.DBusCallFlags.NONE, 3000, None,
    ).unpack()[0]  # fmt: skip
    return sorted(n for n in nombres if n.startswith(_PREFIJO))


def _propiedad(nombre: str, propiedad: str) -> object:
    from gi.repository import Gio, GLib

    return _bus().call_sync(
        nombre, _RUTA, "org.freedesktop.DBus.Properties", "Get",
        GLib.Variant("(ss)", (_REPRODUCTOR, propiedad)), None, Gio.DBusCallFlags.NONE, 3000, None,
    ).unpack()[0]  # fmt: skip


def _estado(nombre: str) -> Sonando:
    try:
        estado = str(_propiedad(nombre, "PlaybackStatus"))
        datos = _propiedad(nombre, "Metadata")
    except Exception:
        estado, datos = "Stopped", {}
    datos = datos if isinstance(datos, dict) else {}
    artistas = datos.get("xesam:artist") or []
    return Sonando(
        reproductor=nombre.removeprefix(_PREFIJO).split(".")[0],
        estado=estado,
        titulo=str(datos.get("xesam:title") or ""),
        artista=", ".join(artistas) if isinstance(artistas, list) else str(artistas),
    )


def elegido() -> str:
    """El que está sonando; si ninguno suena, el primero pausado; si no, cualquiera."""
    nombres = reproductores()
    if not nombres:
        raise SinReproductor("No hay ningún reproductor de música o video abierto.")
    estados = {n: _estado(n).estado for n in nombres}
    for buscado in ("Playing", "Paused"):
        for nombre, estado in estados.items():
            if estado == buscado:
                return nombre
    return nombres[0]


def que_suena() -> Sonando:
    return _estado(elegido())


def ordenar(accion: str) -> Sonando:
    """play, pause, playpause, next, previous, stop."""
    from gi.repository import Gio

    metodos = {
        "play": "Play", "pause": "Pause", "playpause": "PlayPause",
        "next": "Next", "previous": "Previous", "stop": "Stop",
    }  # fmt: skip
    nombre = elegido()
    antes = _estado(nombre)
    _bus().call_sync(
        nombre, _RUTA, _REPRODUCTOR, metodos[accion], None, None, Gio.DBusCallFlags.NONE, 3000,
        None,
    )  # fmt: skip
    # El reproductor tarda un momento en avisar el tema nuevo: leerlo en el acto
    # devolvía el anterior («ahora suena…» el que ya sonaba, 24/09/2026).
    if accion in ("next", "previous"):
        import time

        limite = time.monotonic() + 3.0
        while time.monotonic() < limite:
            time.sleep(0.15)
            despues = _estado(nombre)
            if despues.titulo and despues.titulo != antes.titulo:
                return despues
    else:
        import time

        time.sleep(0.3)
    return _estado(nombre)
