"""Lo que GStreamer no dice de las salidas de PipeWire: por qué puerto suenan.

En una notebook, parlantes y auriculares con cable suelen ser **un solo
dispositivo** con dos puertos: al enchufar los auriculares, el sistema pasa todo
el sonido a ellos. No se pueden separar desde una aplicación, pero sí mostrar
cuál está activo («Audio Interno · Auriculares»), para que elegir «Audio
Interno» no parezca que no hace nada. Se lee de `pw-dump`.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)


def puertos_activos() -> dict[str, str]:
    """`node.name` de cada salida o micrófono → su puerto activo. Vacío si no se sabe."""
    return puertos_desde(_volcado())


def _volcado() -> list[dict[str, Any]]:
    if shutil.which("pw-dump") is None:
        return []
    try:
        crudo = subprocess.run(
            ["pw-dump"], capture_output=True, text=True, timeout=5, check=True
        ).stdout
        objetos: list[dict[str, Any]] = json.loads(crudo)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as error:
        log.debug("No se pudo leer pw-dump: %s", error)
        return []
    return objetos


@dataclass(frozen=True)
class NodoDeAudio:
    """Una salida o un micrófono, como lo ve PipeWire en este instante."""

    nombre: str
    etiqueta: str
    es_salida: bool


def dispositivos() -> list[NodoDeAudio] | None:
    """Las salidas y los micrófonos de ahora, o None si no se puede preguntar.

    Sale de `pw-dump` cada vez, no de un monitor que arrancó al abrir Ce.Ce: es
    lo que PipeWire tiene en este momento (23/09/2026, el usuario conectaba
    dispositivos con Cece abierta y no aparecían).
    """
    if shutil.which("pw-dump") is None:
        return None
    objetos = _volcado()
    return dispositivos_desde(objetos) if objetos else None


def dispositivos_desde(objetos: list[dict[str, Any]]) -> list[NodoDeAudio]:
    """Separada para probarla con un volcado guardado, sin PipeWire."""
    puertos = puertos_desde(objetos)
    encontrados: dict[str, NodoDeAudio] = {}
    for objeto in objetos:
        if objeto.get("type") != "PipeWire:Interface:Node":
            continue
        propiedades = (objeto.get("info") or {}).get("props", {})
        clase = str(propiedades.get("media.class", ""))
        nombre = str(propiedades.get("node.name", ""))
        if clase not in ("Audio/Sink", "Audio/Source") or not nombre:
            continue
        etiqueta = str(
            propiedades.get("node.description") or propiedades.get("node.nick") or nombre
        )
        if nombre in puertos:
            etiqueta = f"{etiqueta} · {puertos[nombre]}"
        encontrados.setdefault(nombre, NodoDeAudio(nombre, etiqueta, clase == "Audio/Sink"))
    return sorted(encontrados.values(), key=lambda n: n.etiqueta.casefold())


def nodos() -> set[str]:
    """Los `node.name` que hay ahora mismo. Vacío si no se puede preguntar."""
    objetos = _volcado()
    return {
        str(o.get("info", {}).get("props", {}).get("node.name", ""))
        for o in objetos
        if o.get("type") == "PipeWire:Interface:Node"
    } - {""}


def puertos_desde(objetos: list[dict[str, Any]]) -> dict[str, str]:
    """Separada para probarla con un volcado guardado, sin PipeWire."""
    rutas: dict[tuple[str, int, int], str] = {}
    for objeto in objetos:
        if objeto.get("type") != "PipeWire:Interface:Device":
            continue
        for ruta in (objeto.get("info") or {}).get("params", {}).get("Route", []):
            if ruta.get("direction") in ("Output", "Input") and "device" in ruta:
                clave = (str(ruta["direction"]), objeto["id"], int(ruta["device"]))
                rutas[clave] = str(ruta.get("description", ""))
    puertos: dict[str, str] = {}
    for objeto in objetos:
        if objeto.get("type") != "PipeWire:Interface:Node":
            continue
        propiedades = (objeto.get("info") or {}).get("props", {})
        direccion = {"Audio/Sink": "Output", "Audio/Source": "Input"}.get(
            str(propiedades.get("media.class"))
        )
        if direccion is None:
            continue
        try:
            clave = (
                direccion,
                int(propiedades["device.id"]),
                int(propiedades["card.profile.device"]),
            )
        except (KeyError, TypeError, ValueError):
            continue
        if clave in rutas and rutas[clave]:
            puertos[str(propiedades.get("node.name", ""))] = rutas[clave]
    return puertos
