"""Cómo se llama a Ce.Ce desde afuera: el atajo Super+C y el arranque con la sesión."""

from __future__ import annotations

import shlex
import sys
from pathlib import Path


def este_comando() -> str:
    """La ruta absoluta de `ce-ce`, para que funcione desde cualquier carpeta."""
    propio = Path(sys.argv[0]).resolve()
    if propio.name == "ce-ce" and propio.exists():
        return shlex.quote(str(propio))
    return f"{shlex.quote(sys.executable)} -m ce_ce"
