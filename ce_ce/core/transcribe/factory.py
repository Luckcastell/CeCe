"""Selección del motor de transcripción.

Igual que la de síntesis: misma forma que en MultiHerramientaLinux —devolver la
interfaz, nunca el motor concreto— pero sin leer configuración, que llega en la
Fase 4.
"""

from __future__ import annotations

from ce_ce.core.transcribe.engine import TranscriptionEngine, TranscriptionError

MOTORES = frozenset({"faster-whisper"})
MOTOR_POR_DEFECTO = "faster-whisper"


def create_engine(backend: str = MOTOR_POR_DEFECTO) -> TranscriptionEngine:
    if backend.strip().lower() not in MOTORES:
        raise TranscriptionError(
            f"Motor de transcripción desconocido: «{backend}». "
            f"Valores admitidos: {', '.join(sorted(MOTORES))}."
        )

    from ce_ce.core.transcribe.faster_whisper_engine import FasterWhisperEngine

    return FasterWhisperEngine()
