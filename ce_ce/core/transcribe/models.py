"""Modelos de datos de una transcripción."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass(frozen=True)
class Segment:
    """Un fragmento de audio transcrito, con sus tiempos en segundos."""

    start: float
    end: float
    text: str

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass
class Transcription:
    """El resultado completo de transcribir un audio.

    `recording_id` apunta a una grabación de la biblioteca; es None cuando el
    audio se importó de fuera.
    """

    segments: list[Segment]
    language: str
    model: str
    duration_ms: int = 0
    source_path: str = ""
    recording_id: int | None = None
    created_at: datetime = field(default_factory=datetime.now)
    id: int | None = None

    @property
    def text(self) -> str:
        """Todo el texto seguido, sin marcas de tiempo."""
        return " ".join(segment.text.strip() for segment in self.segments).strip()

    @property
    def is_empty(self) -> bool:
        return not self.text

    @property
    def source_name(self) -> str:
        return Path(self.source_path).name if self.source_path else ""


@dataclass(frozen=True)
class TranscriptionOptions:
    """Cómo transcribir. Los valores por defecto vienen de la configuración."""

    model: str = "small"
    device: str = "auto"
    compute_type: str = "int8_float16"
    # Vacío = detectar el idioma automáticamente.
    language: str = ""
    beam_size: int = 5
    cpu_threads: int = 0
    # Texto que se le pone delante al modelo como si ya lo hubiera escrito, para
    # que conozca palabras que no están en su vocabulario. Propio de Ce.Ce:
    # sin esto, «Cece» sale «sese», «César» o «sí, sí» (ver core/despertar.py).
    initial_prompt: str = ""
