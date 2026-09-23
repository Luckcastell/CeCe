"""Dictado: micrófono → VAD → transcripción → entrega.

Cada frase se procesa en cuanto la persona hace una pausa, en vez de esperar al
final: es lo que hace que el dictado se sienta en vivo. La transcripción corre
en su propio hilo para no frenar la captura.
"""

from __future__ import annotations

import logging
import queue
import threading
import wave
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from ce_ce.core.audio.devices import AudioDevice
from ce_ce.core.dictation.capture import CaptureError, MicrophoneStream
from ce_ce.core.dictation.models import (
    DictatedSegment,
    DictationOptions,
    DictationState,
)
from ce_ce.core.dictation.vad import SAMPLE_RATE, SpeechChunk, SpeechSegmenter
from ce_ce.core.transcribe.engine import TranscriptionEngine
from ce_ce.core.transcribe.models import TranscriptionOptions

log = logging.getLogger(__name__)


class DictationError(Exception):
    """Fallo durante el dictado. Lleva un mensaje accionable."""


@dataclass
class _Callbacks:
    on_state: Callable[[DictationState], None] | None = None
    on_segment: Callable[[DictatedSegment], None] | None = None
    on_level: Callable[[float], None] | None = None
    on_error: Callable[[str], None] | None = None
    # Propio de Ce.Ce: avisa apenas alguien empieza a hablar, sin esperar a que
    # termine la frase. Es lo que permite cortar a Cece mientras habla.
    on_speech: Callable[[], None] | None = None


class DictationService:
    """Escucha el micrófono y va entregando lo que se dicta.

    Los callbacks llegan desde hilos de trabajo, no desde quien llama: la UI
    tiene que reenviarlos a su hilo con una conexión en cola.
    """

    def __init__(self, engine: TranscriptionEngine) -> None:
        self._engine = engine
        self._state = DictationState.IDLE
        self._stream: MicrophoneStream | None = None
        self._segmenter: SpeechSegmenter | None = None
        self._options = DictationOptions()
        self._queue: queue.Queue[SpeechChunk | None] = queue.Queue()
        self._worker: threading.Thread | None = None
        self._callbacks = _Callbacks()
        self._lock = threading.RLock()
        self._tempdir: TemporaryDirectory[str] | None = None

    # ---- configuración ---------------------------------------------------

    def set_callbacks(
        self,
        on_state: Callable[[DictationState], None] | None = None,
        on_segment: Callable[[DictatedSegment], None] | None = None,
        on_level: Callable[[float], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_speech: Callable[[], None] | None = None,
    ) -> None:
        self._callbacks = _Callbacks(on_state, on_segment, on_level, on_error, on_speech)

    @property
    def state(self) -> DictationState:
        return self._state

    @property
    def is_active(self) -> bool:
        return self._state in (DictationState.LISTENING, DictationState.TRANSCRIBING)

    # ---- control ---------------------------------------------------------

    def start(self, device: AudioDevice, options: DictationOptions) -> None:
        with self._lock:
            if self.is_active:
                return

            self._options = options
            self._segmenter = SpeechSegmenter(
                silence_ms=options.silence_ms,
                min_speech_ms=options.min_speech_ms,
                max_segment_s=options.max_segment_s,
            )
            self._tempdir = TemporaryDirectory(prefix="cece-dictado-")
            self._queue = queue.Queue()

            self._worker = threading.Thread(
                target=self._transcribe_loop, name="dictado-transcripcion", daemon=True
            )
            self._worker.start()

            self._stream = MicrophoneStream(device)
            try:
                self._stream.start(self._on_audio, self._emit_error)
            except CaptureError as exc:
                self._teardown()
                raise DictationError(str(exc)) from exc

            self._set_state(DictationState.LISTENING)

    def stop(self) -> None:
        with self._lock:
            if not self.is_active:
                return
            self._set_state(DictationState.STOPPING)

            if self._stream is not None:
                self._stream.stop()

            # Lo que quedara a medio decir también se transcribe.
            if self._segmenter is not None:
                pendiente = self._segmenter.flush()
                if pendiente is not None:
                    self._queue.put(pendiente)

            self._queue.put(None)
            if self._worker is not None and self._worker is not threading.current_thread():
                self._worker.join(timeout=30.0)

            self._teardown()
            self._set_state(DictationState.IDLE)

    def _teardown(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream = None
        self._segmenter = None
        self._worker = None
        if self._tempdir is not None:
            self._tempdir.cleanup()
            self._tempdir = None

    # ---- audio -----------------------------------------------------------

    def _on_audio(self, block: np.ndarray) -> None:
        if self._callbacks.on_level is not None and len(block):
            self._callbacks.on_level(float(np.sqrt(np.mean(block**2)) * 4))

        segmentador = self._segmenter
        if segmentador is None:
            return
        try:
            hablaba = segmentador.en_voz
            for chunk in segmentador.feed(block):
                self._queue.put(chunk)
            if segmentador.en_voz and not hablaba and self._callbacks.on_speech is not None:
                self._callbacks.on_speech()
        except Exception as exc:
            log.exception("Fallo en la detección de voz")
            self._emit_error(str(exc))

    # ---- transcripción ---------------------------------------------------

    def _transcribe_loop(self) -> None:
        while True:
            chunk = self._queue.get()
            if chunk is None:
                return
            try:
                self._transcribe_chunk(chunk)
            except Exception as exc:
                log.exception("Fallo al transcribir un fragmento dictado")
                self._emit_error(f"No se pudo transcribir lo dictado: {exc}")

    def _transcribe_chunk(self, chunk: SpeechChunk) -> None:
        if self._tempdir is None:
            return
        # Durante la parada se siguen vaciando los fragmentos pendientes, pero
        # el estado ya no debe volver atrás: la interfaz mostraría «escuchando»
        # con el micrófono cerrado.
        deteniendo = self._state is DictationState.STOPPING
        if not deteniendo:
            self._set_state(DictationState.TRANSCRIBING)
        try:
            ruta = Path(self._tempdir.name) / "fragmento.wav"
            _write_wav(ruta, chunk.audio)

            resultado = self._engine.transcribe(
                ruta,
                TranscriptionOptions(
                    model=self._options.model,
                    language=self._options.language,
                    # Con un fragmento de segundos, un beam ancho no compensa:
                    # multiplica el tiempo de espera sin mejorar casi nada.
                    beam_size=1,
                    initial_prompt=self._options.initial_prompt,
                ),
            )
            segmento = DictatedSegment(text=resultado.text, duration_ms=chunk.duration_ms)
            if not segmento.is_empty and self._callbacks.on_segment is not None:
                self._callbacks.on_segment(segmento)
        finally:
            if not deteniendo and self.is_active:
                self._set_state(DictationState.LISTENING)

    # ---- notificación ----------------------------------------------------

    def _set_state(self, state: DictationState) -> None:
        self._state = state
        if self._callbacks.on_state is not None:
            self._callbacks.on_state(state)

    def _emit_error(self, message: str) -> None:
        if self._callbacks.on_error is not None:
            self._callbacks.on_error(message)


def _write_wav(path: Path, audio: np.ndarray) -> None:
    """Guarda el fragmento como WAV porque es lo que consume el transcriptor."""
    muestras = np.clip(audio, -1.0, 1.0)
    with wave.open(str(path), "wb") as salida:
        salida.setnchannels(1)
        salida.setsampwidth(2)
        salida.setframerate(SAMPLE_RATE)
        salida.writeframes((muestras * 32767).astype(np.int16).tobytes())
