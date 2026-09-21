"""La conversación tal como la ve el modelo, independiente del motor que la procese."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Rol = Literal["system", "user", "assistant", "tool"]


@dataclass(frozen=True)
class LlamadaHerramienta:
    nombre: str
    argumentos: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Mensaje:
    rol: Rol
    contenido: str = ""
    # Sólo en los del asistente: lo que pidió ejecutar.
    llamadas: tuple[LlamadaHerramienta, ...] = ()
    # Sólo en los de rol «tool»: de qué herramienta es el resultado.
    herramienta: str = ""


@dataclass(frozen=True)
class Respuesta:
    texto: str
    llamadas: tuple[LlamadaHerramienta, ...] = ()
