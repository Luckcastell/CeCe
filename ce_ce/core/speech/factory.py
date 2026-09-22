"""Selección del motor de síntesis.

Copiada de MultiHerramientaLinux con la misma forma —una factoría que devuelve
la interfaz, nunca el motor concreto— pero sin leer configuración: hasta la
Fase 4 no hay archivo de ajustes, y Piper es el único motor.
"""

from __future__ import annotations

from ce_ce.core.speech.models import SpeechOptions
from ce_ce.core.speech.synthesizer import SpeechError, SpeechSynthesizer

MOTORES = frozenset({"piper"})
MOTOR_POR_DEFECTO = "piper"


def create_synthesizer(backend: str = MOTOR_POR_DEFECTO) -> SpeechSynthesizer:
    if backend.strip().lower() not in MOTORES:
        raise SpeechError(
            f"Motor de voz desconocido: «{backend}». "
            f"Valores admitidos: {', '.join(sorted(MOTORES))}."
        )

    from ce_ce.core.speech.piper_synthesizer import PiperSynthesizer

    return PiperSynthesizer()


def opciones_por_defecto() -> SpeechOptions:
    """La voz con la que lee Cece si nadie eligió otra."""
    return SpeechOptions()
