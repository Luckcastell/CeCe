"""El conjunto de herramientas que se le ofrece al modelo."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from ce_ce.core.herramientas.base import Herramienta


class Registro:
    def __init__(self, herramientas: Iterable[Herramienta] = ()) -> None:
        self._por_nombre: dict[str, Herramienta] = {}
        for herramienta in herramientas:
            self.agregar(herramienta)

    def agregar(self, herramienta: Herramienta) -> None:
        if herramienta.nombre in self._por_nombre:
            raise ValueError(f"Ya hay una herramienta llamada «{herramienta.nombre}»")
        self._por_nombre[herramienta.nombre] = herramienta

    def buscar(self, nombre: str) -> Herramienta | None:
        return self._por_nombre.get(nombre)

    def esquemas(self) -> list[dict[str, Any]]:
        return [h.esquema() for h in self._por_nombre.values()]

    def __len__(self) -> int:
        return len(self._por_nombre)

    def __iter__(self) -> Any:
        return iter(self._por_nombre.values())
