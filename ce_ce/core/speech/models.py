"""Modelos de datos de la síntesis de voz."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Voice:
    """Una voz descargable de Piper.

    `key` es el identificador que entiende el motor, con la forma
    `idioma-nombre-calidad` (por ejemplo `es_AR-daniela-high`).
    """

    key: str
    label: str
    language: str
    quality: str
    size_mb: int

    @property
    def display(self) -> str:
        return f"{self.label} · {self.quality} · {self.size_mb} MB"


@dataclass(frozen=True)
class SpeechOptions:
    """Cómo sintetizar."""

    voice: str = "es_AR-cece"
    # 1.0 es la velocidad natural de la voz. Por encima habla más lento, porque
    # el parámetro estira la duración de cada sonido en lugar de acelerarlo.
    length_scale: float = 1.0
    volume: float = 1.0

    @property
    def speed(self) -> float:
        """Velocidad en el sentido intuitivo: mayor es más rápido."""
        return 1.0 / self.length_scale if self.length_scale else 1.0


@dataclass
class SpeechResult:
    """Audio generado a partir de un texto."""

    path: Path
    sample_rate: int
    duration_ms: int
    voice: str
    characters: int
