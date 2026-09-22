"""Interfaz del motor de síntesis de voz.

Igual que con la transcripción, el backend concreto se elige por configuración.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from ce_ce.core.speech.models import SpeechOptions, SpeechResult

ProgressCallback = Callable[[float], None]
CancelCheck = Callable[[], bool]


class SpeechError(Exception):
    """Fallo al sintetizar. Lleva un mensaje accionable."""


class SpeechCancelled(SpeechError):
    """La persona usuaria canceló la síntesis."""


class VoiceNotAvailable(SpeechError):
    """La voz no está descargada y no se pudo obtener."""


class SpeechSynthesizer(ABC):
    """Convierte texto en un archivo de audio."""

    @abstractmethod
    def synthesize(
        self,
        text: str,
        destination: Path,
        options: SpeechOptions,
        on_progress: ProgressCallback | None = None,
        should_cancel: CancelCheck | None = None,
    ) -> SpeechResult:
        """Genera un WAV con el texto leído. Bloquea: llamar desde un worker."""

    @abstractmethod
    def is_voice_ready(self, voice: str) -> bool:
        """True si la voz ya está en disco y no habrá que descargarla."""

    @abstractmethod
    def download_voice(self, voice: str, on_progress: ProgressCallback | None = None) -> None:
        """Descarga una voz. Bloquea."""

    @abstractmethod
    def unload(self) -> None:
        """Libera la voz cargada en memoria."""

    def warm_up(self, options: SpeechOptions) -> None:
        """Deja la voz lista antes de que haga falta. Bloquea.

        Añadido para Cece, que no lo tenía MultiHerramientaLinux: comprobar que
        el archivo de la voz está no alcanza, porque el modelo se carga recién
        en la primera síntesis —unos tres segundos— y eso caía justo sobre la
        primera frase, que es la que tiene que salir rápido.
        """
        with TemporaryDirectory(prefix="cece-calentar-") as carpeta:
            self.synthesize("Hola.", Path(carpeta) / "calentar.wav", options)
