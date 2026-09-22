"""Super+C para hablarle a Cece, como atajo de teclado de GNOME.

Primero se probó el portal de atajos globales (lo que usa MultiHerramientaLinux)
y no alcanzó: GNOME sólo se lo da a una aplicación que puede identificar, o sea
abierta desde el menú de aplicaciones, y abierta desde una terminal el pedido se
rechaza sin mostrar nada. Un atajo propio de GNOME —lo mismo que se arma a mano
en Configuración → Teclado— anda siempre: ejecuta `ce-ce --dictar`, que le avisa
a la ventana abierta.

Se agrega con su propia ruta (`…/custom-keybindings/ce-ce/`), sin tocar los
atajos que ya haya, y se quita con `ce-ce --quitar-atajo`.
"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)

_ESQUEMA = "org.gnome.settings-daemon.plugins.media-keys"
_ESQUEMA_ATAJO = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
RUTA = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/ce-ce/"
NOMBRE = "Hablarle a Cece"
COMBINACION = "<Super>c"


class SinAtajosDeGnome(Exception):
    """El escritorio no tiene los esquemas de atajos de GNOME."""


def _ajustes(esquema: str, ruta: str | None = None):  # type: ignore[no-untyped-def]
    from gi.repository import Gio

    fuente = Gio.SettingsSchemaSource.get_default()
    if fuente is None or fuente.lookup(esquema, True) is None:
        raise SinAtajosDeGnome("Este escritorio no es GNOME, o no tiene atajos propios.")
    return Gio.Settings.new_with_path(esquema, ruta) if ruta else Gio.Settings.new(esquema)


def ocupada_por() -> str:
    """Otro atajo propio que ya use Super+C, para avisar antes de pisarlo."""
    base = _ajustes(_ESQUEMA)
    for ruta in base.get_strv("custom-keybindings"):
        if ruta == RUTA:
            continue
        otro = _ajustes(_ESQUEMA_ATAJO, ruta)
        if otro.get_string("binding").lower() == COMBINACION.lower():
            return str(otro.get_string("name")) or ruta
    return ""


def instalar(comando: str) -> None:
    base = _ajustes(_ESQUEMA)
    rutas = base.get_strv("custom-keybindings")
    atajo = _ajustes(_ESQUEMA_ATAJO, RUTA)
    atajo.set_string("name", NOMBRE)
    atajo.set_string("command", comando)
    atajo.set_string("binding", COMBINACION)
    if RUTA not in rutas:
        base.set_strv("custom-keybindings", [*rutas, RUTA])
    _guardar()


def quitar() -> None:
    base = _ajustes(_ESQUEMA)
    rutas = base.get_strv("custom-keybindings")
    if RUTA in rutas:
        base.set_strv("custom-keybindings", [r for r in rutas if r != RUTA])
    atajo = _ajustes(_ESQUEMA_ATAJO, RUTA)
    for clave in ("name", "command", "binding"):
        atajo.reset(clave)
    _guardar()


def instalado() -> bool:
    try:
        return RUTA in _ajustes(_ESQUEMA).get_strv("custom-keybindings")
    except SinAtajosDeGnome:
        return False


def _guardar() -> None:
    from gi.repository import Gio

    Gio.Settings.sync()
