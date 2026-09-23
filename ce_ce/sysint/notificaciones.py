"""Las notificaciones del escritorio, para los avisos con la ventana cerrada (Fase 6).

Por `org.freedesktop.Notifications` y no por `Gio.Notification`: la de GIO
deja que GNOME resuelva la aplicación por su `.desktop`, y Ce.Ce sin empaquetar
no tiene uno instalado. La interfaz de freedesktop la atiende cualquier
escritorio, sin requisitos.
"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)

_DESTINO = "org.freedesktop.Notifications"
_RUTA = "/org/freedesktop/Notifications"


def notificar(titulo: str, cuerpo: str, icono: str = "user-available-symbolic") -> None:
    """Muestra una notificación. Si no se puede, lo anota y sigue: es un extra."""
    from gi.repository import Gio, GLib

    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call(
            _DESTINO,
            _RUTA,
            _DESTINO,
            "Notify",
            GLib.Variant(
                "(susssasa{sv}i)",
                ("Ce.Ce", 0, icono, titulo, cuerpo, [], {}, -1),
            ),
            None,
            Gio.DBusCallFlags.NONE,
            3000,
            None,
            None,
        )
    except GLib.Error as error:
        log.warning("No se pudo mostrar la notificación: %s", error)
