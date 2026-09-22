"""Enumeración de fuentes de audio de PipeWire.

Los micrófonos aparecen como dispositivos `Audio/Source`. El audio del sistema
**no** aparece como fuente: se captura apuntando `pipewiresrc` al sink
(`Audio/Sink`) y pidiendo su monitor con `stream.capture.sink=true`.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Any

from ce_ce.core.audio.gst import require_gst

log = logging.getLogger(__name__)

MIC_CLASS = "Audio/Source"
SINK_CLASS = "Audio/Sink"


class DeviceKind(Enum):
    MICROPHONE = "microphone"
    SYSTEM = "system"


@dataclass(frozen=True)
class AudioDevice:
    """Una fuente grabable.

    `target` es lo que consume la propiedad `target-object` de `pipewiresrc`:
    el serial del objeto si PipeWire lo expone, y si no el nombre del nodo.
    """

    target: str
    name: str
    description: str
    kind: DeviceKind

    @property
    def capture_sink(self) -> bool:
        """Los dispositivos de sistema se graban desde el monitor del sink."""
        return self.kind is DeviceKind.SYSTEM

    @property
    def label(self) -> str:
        return self.description or self.name or self.target


def device_from_properties(
    properties: dict[str, Any], display_name: str = ""
) -> AudioDevice | None:
    """Convierte las propiedades de un `Gst.Device` en un `AudioDevice`.

    Separada de la enumeración para poder testearla sin hardware. Devuelve None
    si el dispositivo no es de audio o no se lo puede direccionar.
    """
    media_class = str(properties.get("media.class", ""))
    if media_class == MIC_CLASS:
        kind = DeviceKind.MICROPHONE
    elif media_class == SINK_CLASS:
        kind = DeviceKind.SYSTEM
    else:
        return None

    node_name = str(properties.get("node.name", ""))
    serial = properties.get("object.serial")
    target = str(serial) if serial not in (None, "") else node_name
    if not target:
        log.debug("Se ignora un dispositivo sin identificador: %s", properties)
        return None

    description = (
        display_name
        or str(properties.get("node.description", ""))
        or str(properties.get("device.description", ""))
    )
    if kind is DeviceKind.SYSTEM and description:
        # PipeWire ya lo llama «Monitor of X»; se quita para no decirlo dos veces.
        for prefijo in ("Monitor of ", "Monitor de "):
            if description.startswith(prefijo):
                description = description[len(prefijo) :]
        description = f"Audio del sistema ({description})"

    return AudioDevice(target=target, name=node_name, description=description, kind=kind)


def deduplicate(devices: list[AudioDevice]) -> list[AudioDevice]:
    """Quita repeticiones conservando el orden.

    El `DeviceMonitor` entrega el mismo nodo una vez por filtro registrado, y en
    el caso de una salida lo entrega además como sink y como «Monitor of…», que
    comparten serial. Se identifican por destino y tipo.
    """
    vistos: set[tuple[str, DeviceKind]] = set()
    unicos: list[AudioDevice] = []
    for device in devices:
        clave = (device.target, device.kind)
        if clave in vistos:
            continue
        vistos.add(clave)
        unicos.append(device)
    return unicos


def _properties_to_dict(structure: Any) -> dict[str, Any]:
    """`Gst.Structure` no es un mapping: hay que recorrer sus campos por índice."""
    if structure is None:
        return {}
    return {
        structure.nth_field_name(i): structure.get_value(structure.nth_field_name(i))
        for i in range(structure.n_fields())
    }


def list_devices() -> list[AudioDevice]:
    """Fuentes grabables: micrófonos primero, luego las salidas monitorizables."""
    gst = require_gst()

    monitor = gst.DeviceMonitor.new()
    for caps_class in (MIC_CLASS, SINK_CLASS):
        monitor.add_filter(caps_class, None)

    if not monitor.start():
        log.warning("No se pudo iniciar el monitor de dispositivos de GStreamer")
        return []

    try:
        devices = []
        for device in monitor.get_devices() or []:
            parsed = device_from_properties(
                _properties_to_dict(device.get_properties()), device.get_display_name()
            )
            if parsed is not None:
                devices.append(parsed)
    finally:
        monitor.stop()

    devices = deduplicate(devices)
    devices.sort(key=lambda d: (d.kind is DeviceKind.SYSTEM, d.label.lower()))
    log.info("Dispositivos de audio detectados: %d", len(devices))
    return devices


def default_microphone(devices: list[AudioDevice]) -> AudioDevice | None:
    return next((d for d in devices if d.kind is DeviceKind.MICROPHONE), None)


def default_system_source(devices: list[AudioDevice]) -> AudioDevice | None:
    return next((d for d in devices if d.kind is DeviceKind.SYSTEM), None)


def find_by_target(devices: list[AudioDevice], target: str) -> AudioDevice | None:
    """Busca por serial o por nombre de nodo.

    El serial cambia entre sesiones de PipeWire, así que una preferencia guardada
    en la configuración puede no volver a encontrarse por ese camino; el nombre
    del nodo sí es estable.
    """
    if not target:
        return None
    return next((d for d in devices if target in (d.target, d.name)), None)


# --- Salidas, para elegir por dónde habla Cece (propio de Ce.Ce) -------------------


@dataclass(frozen=True)
class Salida:
    """Un dispositivo por donde se puede reproducir.

    Se identifica por `nombre` (`node.name`), que es estable entre sesiones y es
    lo que acepta `target-object`: el serial cambia cada vez (ver `find_by_target`).
    """

    nombre: str
    descripcion: str

    @property
    def es_bluetooth(self) -> bool:
        return self.nombre.startswith("bluez_output")

    @property
    def etiqueta(self) -> str:
        return self.descripcion or self.nombre


def salida_desde_propiedades(
    propiedades: dict[str, Any], nombre_visible: str = ""
) -> Salida | None:
    """Separada de la enumeración para poder probarla sin hardware."""
    if str(propiedades.get("media.class", "")) != SINK_CLASS:
        return None
    nombre = str(propiedades.get("node.name", ""))
    if not nombre:
        return None
    descripcion = (
        nombre_visible
        or str(propiedades.get("node.description", ""))
        or str(propiedades.get("device.description", ""))
    )
    return Salida(nombre=nombre, descripcion=descripcion)


def listar_salidas() -> list[Salida]:
    """Las salidas conectadas ahora, sin repetir, por nombre legible."""
    gst = require_gst()
    monitor = gst.DeviceMonitor.new()
    monitor.add_filter(SINK_CLASS, None)
    if not monitor.start():
        log.warning("No se pudo iniciar el monitor de dispositivos de GStreamer")
        return []
    try:
        vistas: dict[str, Salida] = {}
        for device in monitor.get_devices() or []:
            salida = salida_desde_propiedades(
                _properties_to_dict(device.get_properties()), device.get_display_name()
            )
            if salida is not None:
                vistas.setdefault(salida.nombre, salida)
    finally:
        monitor.stop()
    return sorted(vistas.values(), key=lambda s: s.etiqueta.lower())


def buscar_salida(salidas: list[Salida], nombre: str) -> Salida | None:
    return next((s for s in salidas if s.nombre == nombre), None)
