"""Interfaz del motor de transcripción.

El motor concreto se elige por configuración (`transcribe.backend`), no
importando una implementación desde quien la usa.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path

from ce_ce.core.transcribe.models import Transcription, TranscriptionOptions

ProgressCallback = Callable[[float], None]
CancelCheck = Callable[[], bool]


class TranscriptionError(Exception):
    """Fallo al transcribir. Lleva un mensaje accionable."""


class TranscriptionCancelled(TranscriptionError):
    """La persona usuaria canceló la transcripción."""


class ModelNotAvailable(TranscriptionError):
    """El modelo no está descargado y no se pudo obtener."""


class TranscriptionEngine(ABC):
    """Convierte audio en texto con marcas de tiempo."""

    @abstractmethod
    def transcribe(
        self,
        audio_path: Path,
        options: TranscriptionOptions,
        on_progress: ProgressCallback | None = None,
        should_cancel: CancelCheck | None = None,
    ) -> Transcription:
        """Transcribe un archivo. Bloquea: llamar desde un worker.

        `on_progress` recibe una fracción de 0.0 a 1.0. `should_cancel` se
        consulta entre segmentos; si devuelve True se lanza
        `TranscriptionCancelled`.
        """

    @abstractmethod
    def is_model_ready(self, options: TranscriptionOptions) -> bool:
        """True si el modelo ya está en disco y no habrá que descargarlo."""

    @abstractmethod
    def unload(self) -> None:
        """Libera el modelo de memoria."""

    def precargar(self, options: TranscriptionOptions) -> None:  # noqa: B027
        """Deja el modelo cargado antes de la primera frase (propio de Ce.Ce).

        Por defecto no hace nada: un motor que carga rápido no lo necesita.
        """

    @property
    @abstractmethod
    def active_device(self) -> str:
        """Dispositivo realmente en uso: «cpu» o «cuda»."""
