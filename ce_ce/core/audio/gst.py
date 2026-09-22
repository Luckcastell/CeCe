"""Acceso al backend de GStreamer.

`gi` se importa dentro de las funciones, nunca a nivel de módulo: así el resto
del core sigue siendo importable y testeable en una máquina donde PyGObject no
esté compilado, y la ausencia se reporta con un mensaje accionable en lugar de
un ImportError a mitad del arranque.
"""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger(__name__)

_INSTALL_HINT = (
    "Falta PyGObject o los plugins de GStreamer. Instalá las dependencias del sistema con:\n"
    "  sudo apt install libgirepository-2.0-dev meson ninja-build "
    "gstreamer1.0-pipewire gstreamer1.0-plugins-good\n"
    "y después, dentro del proyecto: uv add pygobject"
)

_initialized = False


class AudioBackendUnavailable(Exception):
    """GStreamer no está disponible. Lleva instrucciones de instalación."""


def require_gst() -> Any:
    """Devuelve el módulo `Gst` ya inicializado.

    Inicializa GStreamer una sola vez por proceso; llamarla de más es barato.
    """
    global _initialized
    try:
        import gi

        gi.require_version("Gst", "1.0")
        from gi.repository import Gst
    except (ImportError, ValueError) as exc:
        raise AudioBackendUnavailable(f"{_INSTALL_HINT}\n\nDetalle: {exc}") from exc

    if not _initialized:
        Gst.init(None)
        _initialized = True
        log.info("GStreamer %s inicializado", Gst.version_string())

    return Gst


def require_gst_app() -> Any:
    """Devuelve el módulo `GstApp`, necesario para usar `appsink` desde Python.

    Sin importarlo, `pipeline.get_by_name("salida")` devuelve un elemento
    genérico y métodos como `try_pull_sample` no existen en él.
    """
    require_gst()
    try:
        import gi

        gi.require_version("GstApp", "1.0")
        from gi.repository import GstApp
    except (ImportError, ValueError) as exc:
        raise AudioBackendUnavailable(
            "Falta el plugin «app» de GStreamer. Instalalo con: "
            "sudo apt install gstreamer1.0-plugins-base\n\n"
            f"Detalle: {exc}"
        ) from exc
    return GstApp


def is_available() -> bool:
    """True si se puede grabar en esta máquina. No lanza."""
    try:
        require_gst()
    except AudioBackendUnavailable:
        return False
    return True


def missing_elements(names: list[str]) -> list[str]:
    """De los elementos pedidos, los que no estén registrados en GStreamer."""
    gst = require_gst()
    registry = gst.Registry.get()
    return [name for name in names if registry.find_feature(name, gst.ElementFactory) is None]
