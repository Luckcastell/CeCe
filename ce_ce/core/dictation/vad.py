"""Segmentación de voz continua.

Usa el Silero VAD que faster-whisper ya trae empaquetado en ONNX, de modo que el
dictado no suma dependencias: es el mismo modelo que PLAN.md preveía, sin
arrastrar torch.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

# Silero trabaja a 16 kHz con ventanas de 512 muestras (32 ms).
SAMPLE_RATE = 16000
WINDOW_SAMPLES = 512

# Por encima de este valor se considera voz. Es el umbral que recomienda Silero.
_SPEECH_THRESHOLD = 0.5
# Histéresis: para dar por terminada la voz hace falta bajar más, si no un
# titubeo en mitad de una palabra parece silencio y corta la frase.
_SILENCE_THRESHOLD = 0.35


class VadUnavailable(Exception):
    """No se pudo cargar el detector de voz. Lleva un mensaje accionable."""


@dataclass
class SpeechChunk:
    """Audio de una frase completa, lista para transcribir."""

    audio: np.ndarray
    duration_ms: int
    reason: str = "silence"


class SpeechSegmenter:
    """Acumula audio y avisa cuando hay una frase completa.

    Se le van pasando bloques de audio con `feed`; devuelve un `SpeechChunk`
    cuando detecta que la persona terminó de hablar, o cuando el fragmento llega
    al tope de duración.
    """

    def __init__(
        self,
        silence_ms: int = 800,
        min_speech_ms: int = 300,
        max_segment_s: float = 20.0,
        speech_pad_ms: int = 200,
    ) -> None:
        self._model: Any = None
        self._silence_windows = max(1, int(silence_ms / 1000 * SAMPLE_RATE / WINDOW_SAMPLES))
        self._min_speech_samples = int(min_speech_ms / 1000 * SAMPLE_RATE)
        self._max_samples = int(max_segment_s * SAMPLE_RATE)
        self._pad_samples = int(speech_pad_ms / 1000 * SAMPLE_RATE)

        self._buffer = np.zeros(0, dtype=np.float32)
        self._speech: list[np.ndarray] = []
        self._pre_speech = np.zeros(0, dtype=np.float32)
        self._in_speech = False
        self._silent_windows = 0

    # ---- modelo ---------------------------------------------------------

    def _ensure_model(self) -> Any:
        if self._model is None:
            try:
                from faster_whisper.vad import get_vad_model

                # Devuelve el modelo cacheado, con la ruta al ONNX que
                # faster-whisper ya trae empaquetado.
                self._model = get_vad_model()
            except Exception as exc:
                raise VadUnavailable(
                    f"No se pudo cargar el detector de voz: {exc}. "
                    f"Comprobá que faster-whisper esté instalado correctamente."
                ) from exc
        return self._model

    def _probabilities(self, block: np.ndarray) -> list[float]:
        """Probabilidad de voz de cada ventana de 512 muestras del bloque.

        El modelo no lleva estado entre llamadas: toma el contexto de las
        muestras anteriores dentro del propio array, así que se le pasa el
        bloque entero en vez de ventana a ventana.
        """
        model = self._ensure_model()
        try:
            salida = model(block.astype(np.float32))
        except Exception as exc:
            raise VadUnavailable(f"Falló el detector de voz: {exc}") from exc
        return [float(p) for p in np.asarray(salida).reshape(-1)]

    # ---- segmentación ---------------------------------------------------

    @property
    def en_voz(self) -> bool:
        """Si ahora mismo se está hablando (propio de Ce.Ce: para interrumpir)."""
        return self._in_speech

    def feed(self, audio: np.ndarray) -> list[SpeechChunk]:
        """Procesa audio nuevo y devuelve las frases que se hayan cerrado."""
        self._buffer = np.concatenate([self._buffer, audio.astype(np.float32)])

        completas = len(self._buffer) // WINDOW_SAMPLES
        if completas == 0:
            return []

        bloque = self._buffer[: completas * WINDOW_SAMPLES]
        self._buffer = self._buffer[completas * WINDOW_SAMPLES :]

        cerrados: list[SpeechChunk] = []
        for indice, probabilidad in enumerate(self._probabilities(bloque)):
            ventana = bloque[indice * WINDOW_SAMPLES : (indice + 1) * WINDOW_SAMPLES]
            chunk = self._process_window(ventana, probabilidad)
            if chunk is not None:
                cerrados.append(chunk)
        return cerrados

    def _process_window(self, window: np.ndarray, probabilidad: float) -> SpeechChunk | None:

        if not self._in_speech:
            if probabilidad >= _SPEECH_THRESHOLD:
                self._in_speech = True
                self._silent_windows = 0
                # El arranque se pierde mientras el VAD decide: se recupera del
                # audio previo, si no las frases empiezan cortadas.
                self._speech = [self._pre_speech, window]
                self._pre_speech = np.zeros(0, dtype=np.float32)
            else:
                self._remember_pre_speech(window)
            return None

        self._speech.append(window)

        if probabilidad < _SILENCE_THRESHOLD:
            self._silent_windows += 1
            if self._silent_windows >= self._silence_windows:
                return self._close("silence")
        else:
            self._silent_windows = 0

        if sum(len(parte) for parte in self._speech) >= self._max_samples:
            return self._close("max_duration")
        return None

    def _remember_pre_speech(self, window: np.ndarray) -> None:
        self._pre_speech = np.concatenate([self._pre_speech, window])[-self._pad_samples :]

    def _close(self, reason: str) -> SpeechChunk | None:
        audio = np.concatenate(self._speech) if self._speech else np.zeros(0, dtype=np.float32)
        self._speech = []
        self._in_speech = False
        self._silent_windows = 0

        if len(audio) < self._min_speech_samples:
            # Un chasquido o una tos: no vale la pena molestar al transcriptor.
            log.debug("Fragmento descartado por corto: %d muestras", len(audio))
            return None

        return SpeechChunk(
            audio=audio, duration_ms=int(len(audio) / SAMPLE_RATE * 1000), reason=reason
        )

    def flush(self) -> SpeechChunk | None:
        """Cierra lo que quede pendiente. Se llama al detener el dictado."""
        if not self._in_speech:
            return None
        return self._close("flush")

    def reset(self) -> None:
        self._buffer = np.zeros(0, dtype=np.float32)
        self._speech = []
        self._pre_speech = np.zeros(0, dtype=np.float32)
        self._in_speech = False
        self._silent_windows = 0
