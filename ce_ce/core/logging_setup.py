"""Registro de eventos a archivo y a consola."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from ce_ce.core import paths

_FORMATO = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def setup_logging(nivel: str = "INFO") -> None:
    """Configura el registro raíz. Llamar una sola vez, al arrancar."""
    raiz = logging.getLogger()
    if raiz.handlers:
        return

    raiz.setLevel(getattr(logging, nivel.upper(), logging.INFO))

    consola = logging.StreamHandler()
    consola.setFormatter(logging.Formatter(_FORMATO))
    raiz.addHandler(consola)

    # Si el directorio de estado no se puede escribir, la aplicación tiene que
    # arrancar igual: el registro a archivo es una comodidad, no un requisito.
    try:
        paths.state_dir().mkdir(parents=True, exist_ok=True)
        archivo = RotatingFileHandler(
            paths.log_file(), maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
        archivo.setFormatter(logging.Formatter(_FORMATO))
        raiz.addHandler(archivo)
    except OSError as error:
        raiz.warning("No se pudo escribir el registro en archivo: %s", error)
