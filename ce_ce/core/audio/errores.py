"""Traducir los fallos de GStreamer a algo que se pueda hacer.

En MultiHerramientaLinux estas dos funciones viven dentro del grabador, que acá
no existe: Cece captura el micrófono pero no graba nada a disco. Se copiaron a un
módulo propio en vez de arrastrar el grabador entero.
"""

from __future__ import annotations


def quote(value: str) -> str:
    """Entrecomilla un valor para `parse_launch` si lleva caracteres conflictivos."""
    if value and not any(c in value for c in " \"'!,="):
        return value
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def friendly_error(message: str) -> str:
    """Traduce los fallos habituales de GStreamer a algo accionable."""
    lowered = message.lower()
    if "busy" in lowered or "resource" in lowered:
        return (
            f"El dispositivo de audio no está disponible: {message}. "
            "Puede que otra aplicación lo esté usando en exclusiva."
        )
    if "not-negotiated" in lowered or "negotiat" in lowered:
        return (
            f"El dispositivo no admite el formato pedido: {message}. "
            "Probá con otra frecuencia de muestreo en la configuración."
        )
    if "permission" in lowered or "denied" in lowered:
        return f"Sin permiso para acceder al audio: {message}."
    return f"Fallo en la captura de audio: {message}"
