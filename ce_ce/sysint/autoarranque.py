"""Abrir Cece al iniciar la sesión, sin ventana (Fase 6).

Un `.desktop` en `~/.config/autostart`, que es lo que lee GNOME al entrar: lo
mismo que agrega a mano la aplicación «Aplicaciones al inicio». Lo escribe el
código de Ce.Ce cuando se prende la opción en Preferencias, nunca una
herramienta del modelo: por eso crear archivos no puede tocar carpetas ocultas
(ver `core/herramientas/sistema.py`).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from ce_ce import APP_ID, NOMBRE_ASISTENTE

log = logging.getLogger(__name__)


def ruta() -> Path:
    crudo = os.environ.get("XDG_CONFIG_HOME")
    base = Path(crudo) if crudo and Path(crudo).is_absolute() else Path.home() / ".config"
    return base / "autostart" / f"{APP_ID}.desktop"


def contenido(comando: str) -> str:
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={NOMBRE_ASISTENTE}\n"
        "Comment=Asistente personal con un modelo de IA local, escuchando en segundo plano\n"
        f"Exec={comando} --segundo-plano\n"
        "Icon=user-available-symbolic\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n"
    )


def instalado() -> bool:
    return ruta().is_file()


def instalar(comando: str) -> None:
    destino = ruta()
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(contenido(comando), encoding="utf-8")
    log.info("Cece va a arrancar con la sesión (%s)", destino)


def quitar() -> None:
    destino = ruta()
    if destino.exists():
        destino.unlink()
        log.info("Cece ya no arranca con la sesión")
