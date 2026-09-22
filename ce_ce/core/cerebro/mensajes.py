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


# --- Para guardar la memoria de una charla (historial.py) ------------------------
# La memoria del modelo se guarda junto a la charla para retomarla con el mismo
# contexto. Nunca contiene la contraseña: el guardián la verifica sin que entre
# a ningún mensaje (test_la_contrasena_nunca_llega_al_modelo).

_ROLES: frozenset[str] = frozenset({"system", "user", "assistant", "tool"})


def a_dict(mensaje: Mensaje) -> dict[str, Any]:
    return {
        "rol": mensaje.rol,
        "contenido": mensaje.contenido,
        "llamadas": [{"nombre": ll.nombre, "argumentos": ll.argumentos} for ll in mensaje.llamadas],
        "herramienta": mensaje.herramienta,
    }


def de_dict(crudo: Any) -> Mensaje | None:
    """Lo inverso de `a_dict`. Lo que no se entiende se descarta, no rompe."""
    if not isinstance(crudo, dict) or crudo.get("rol") not in _ROLES:
        return None
    llamadas = tuple(
        LlamadaHerramienta(str(ll.get("nombre", "")), dict(ll.get("argumentos") or {}))
        for ll in crudo.get("llamadas") or []
        if isinstance(ll, dict) and ll.get("nombre")
    )
    return Mensaje(
        rol=crudo["rol"],
        contenido=str(crudo.get("contenido", "")),
        llamadas=llamadas,
        herramienta=str(crudo.get("herramienta", "")),
    )
