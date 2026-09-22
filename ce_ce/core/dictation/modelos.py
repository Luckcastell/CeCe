"""Catálogo de modelos de transcripción, para poder elegir desde el menú.

Los tiempos son los medidos en esta máquina con una frase de unos cuatro
segundos, transcribiendo en CPU. Sirven para elegir con una idea de lo que se
gana y lo que se pierde, no como promesa.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModeloDictado:
    clave: str
    etiqueta: str
    tamano_mb: int
    comentario: str

    @property
    def display(self) -> str:
        return f"{self.etiqueta} · {self.tamano_mb} MB · {self.comentario}"


MODELOS: tuple[ModeloDictado, ...] = (
    ModeloDictado("tiny", "Tiny", 75, "el más rápido, 0,8 s"),
    ModeloDictado("base", "Base", 145, "equilibrado, 1,2 s"),
    ModeloDictado("small", "Small", 484, "el más preciso, 3,1 s"),
    ModeloDictado("medium", "Medium", 1530, "muy lento en CPU"),
)

MODELO_POR_DEFECTO = "base"


def buscar(clave: str) -> ModeloDictado | None:
    return next((modelo for modelo in MODELOS if modelo.clave == clave), None)
