"""La interfaz de un motor de lenguaje. Hoy hay uno, Ollama; la puerta queda abierta."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Protocol

from ce_ce.core.cerebro.mensajes import Mensaje, Respuesta


class MotorNoDisponible(Exception):
    """El motor no responde o le falta el modelo. El mensaje dice qué hacer."""


class Motor(Protocol):
    def responder(
        self,
        mensajes: Sequence[Mensaje],
        herramientas: Sequence[dict[str, Any]],
        al_escribir: Callable[[str], None],
    ) -> Respuesta:
        """Genera la respuesta completa, avisando cada fragmento de texto al llegar.

        El aviso por fragmentos es lo que va a permitir, en la Fase 3, empezar a
        hablar la primera frase mientras el modelo sigue escribiendo la segunda.
        """
        ...
