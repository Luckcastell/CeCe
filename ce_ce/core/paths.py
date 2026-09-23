"""Rutas de la aplicación según la especificación XDG Base Directory.

Las rutas se resuelven en cada llamada leyendo el entorno, nunca se fijan como
constantes: es lo que permite que Flatpak las redirija sin tocar el código.
"""

from __future__ import annotations

import os
from pathlib import Path

from ce_ce import APP_NAME


def _xdg_dir(var: str, fallback: str) -> Path:
    """Devuelve `$var/APP_NAME`, o `~/fallback/APP_NAME` si la variable no es utilizable.

    Una ruta relativa en una variable XDG es inválida según la especificación,
    así que se ignora y se usa el fallback.
    """
    crudo = os.environ.get(var)
    base = Path(crudo) if crudo else None
    if base is None or not base.is_absolute():
        base = Path.home() / fallback
    return base / APP_NAME


def config_dir() -> Path:
    """Configuración editable por la persona usuaria."""
    return _xdg_dir("XDG_CONFIG_HOME", ".config")


def data_dir() -> Path:
    """Datos que hay que conservar."""
    return _xdg_dir("XDG_DATA_HOME", ".local/share")


def state_dir() -> Path:
    """Estado prescindible pero persistente: logs, tamaño de la ventana."""
    return _xdg_dir("XDG_STATE_HOME", ".local/state")


def cache_dir() -> Path:
    """Datos regenerables: modelos de voz descargados en el primer uso."""
    return _xdg_dir("XDG_CACHE_HOME", ".cache")


def config_file() -> Path:
    return config_dir() / "config.toml"


def log_file() -> Path:
    return state_dir() / f"{APP_NAME}.log"


def models_dir() -> Path:
    return cache_dir() / "models"


def voces_dir() -> Path:
    """Las voces de Piper. En datos y no en caché: la propia (`es_AR-cece`) no se
    puede volver a bajar de ningún lado, así que hay que conservarla."""
    return data_dir() / "voces"


def historial_db() -> Path:
    """Las conversaciones guardadas (Fase 2)."""
    return data_dir() / "historial.sqlite3"


def memoria_db() -> Path:
    """Lo que Cece recuerda entre charlas y los recordatorios (Fase 6)."""
    return data_dir() / "memoria.sqlite3"


def ensure_dirs() -> None:
    """Crea los directorios necesarios. Idempotente; se llama una vez al arrancar."""
    for directorio in (config_dir(), data_dir(), state_dir(), cache_dir()):
        directorio.mkdir(parents=True, exist_ok=True)
