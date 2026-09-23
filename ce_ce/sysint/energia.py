"""Si la notebook anda con la batería.

Importa porque la escucha continua tiene el micrófono abierto todo el tiempo y,
a batería, la CPU baja a ~1 GHz: todo tarda unas tres veces más (CLAUDE.md).
Por eso se puede apagar sola al desenchufar.

Ojo con lo que se mira: en `/sys/class/power_supply` no están sólo el cargador y
la batería. Los puertos USB-C aparecen como fuentes y uno vacío dice
«Discharging» para siempre, así que buscar esa palabra en cualquier fuente daba
«está a batería» con la máquina enchufada (le pasó al usuario el 22/09/2026).
Manda el cargador: si hay uno enchufado, no está a batería.
"""

from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger(__name__)

_FUENTES = Path("/sys/class/power_supply")


def a_bateria(carpeta: Path | None = None) -> bool:
    """True si está andando con la batería. Sin batería (una PC de escritorio), False."""
    try:
        fuentes = sorted((carpeta or _FUENTES).iterdir())
    except OSError as error:
        log.debug("No se pudo leer el estado de la energía: %s", error)
        return False
    if any(_leer(f, "type") == "Mains" and _leer(f, "online") == "1" for f in fuentes):
        return False
    return any(
        _leer(f, "type") == "Battery" and _leer(f, "status") == "Discharging" for f in fuentes
    )


def nivel_de_bateria(carpeta: Path | None = None) -> int | None:
    """El porcentaje de carga de la batería, o None si no hay (o no se sabe)."""
    try:
        fuentes = sorted((carpeta or _FUENTES).iterdir())
    except OSError:
        return None
    for fuente in fuentes:
        if _leer(fuente, "type") == "Battery":
            capacidad = _leer(fuente, "capacity")
            if capacidad.isdecimal():
                return int(capacidad)
    return None


def _leer(fuente: Path, archivo: str) -> str:
    try:
        return (fuente / archivo).read_text().strip()
    except OSError:
        return ""
