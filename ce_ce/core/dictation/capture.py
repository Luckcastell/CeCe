"""Captura continua del micrófono hacia Python.

A diferencia de la grabadora, que escribe a disco, acá el audio tiene que llegar
al proceso para pasarlo por el VAD y por Whisper. Eso se hace con un `appsink`
al final del mismo tipo de pipeline.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

import numpy as np

from ce_ce.core.audio.devices import AudioDevice
from ce_ce.core.audio.errores import friendly_error as _friendly_error
from ce_ce.core.audio.errores import quote as _quote
from ce_ce.core.audio.gst import require_gst, require_gst_app
from ce_ce.core.dictation.vad import SAMPLE_RATE

log = logging.getLogger(__name__)

# Bloques de 100 ms: suficientemente cortos para que el dictado responda y
# suficientemente largos para no despertar al proceso cien veces por segundo.
_BLOCK_MS = 100


class CaptureError(Exception):
    """No se pudo capturar del micrófono. Lleva un mensaje accionable."""


class MicrophoneStream:
    """Entrega bloques de audio mono a 16 kHz mientras esté en marcha."""

    def __init__(self, device: AudioDevice) -> None:
        self._device = device
        self._pipeline: Any = None
        self._appsink: Any = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._on_audio: Callable[[np.ndarray], None] | None = None
        self._on_error: Callable[[str], None] | None = None

    @property
    def is_running(self) -> bool:
        return self._pipeline is not None

    def build_description(self) -> str:
        """Pipeline de captura. Aislado para poder testearlo sin audio."""
        # Sin destino, el micrófono predeterminado del sistema (propio de Ce.Ce).
        # Ojo: con un destino que no existe, PipeWire tampoco falla, usa el
        # predeterminado; quien quiera evitarlo se fija antes de arrancar.
        if self._device.target:
            partes = [f"pipewiresrc target-object={_quote(self._device.target)}"]
        else:
            partes = ["pipewiresrc"]
        if self._device.capture_sink:
            partes[0] += ' stream-properties="p,stream.capture.sink=true"'
        partes += [
            "audioconvert",
            "audioresample",
            f"audio/x-raw,format=S16LE,rate={SAMPLE_RATE},channels=1",
            # sync=false: interesa el audio según llega, no reproducirlo a tiempo.
            "appsink name=salida emit-signals=false max-buffers=10 drop=true sync=false",
        ]
        return " ! ".join(partes)

    def start(
        self,
        on_audio: Callable[[np.ndarray], None],
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        if self.is_running:
            return

        gst = require_gst()
        require_gst_app()
        self._on_audio = on_audio
        self._on_error = on_error

        descripcion = self.build_description()
        log.info("Pipeline de dictado: %s", descripcion)
        try:
            pipeline = gst.parse_launch(descripcion)
        except Exception as exc:
            raise CaptureError(f"No se pudo preparar la captura de audio: {exc}") from exc

        self._pipeline = pipeline
        self._appsink = pipeline.get_by_name("salida")
        self._stop.clear()

        if pipeline.set_state(gst.State.PLAYING) == gst.StateChangeReturn.FAILURE:
            self.stop()
            raise CaptureError(
                "No se pudo abrir el micrófono. Comprobá que siga conectado y que "
                "ninguna otra aplicación lo tenga en uso exclusivo."
            )

        self._thread = threading.Thread(target=self._pump, name="dictado-audio", daemon=True)
        self._thread.start()

    def _pump(self) -> None:
        gst = require_gst()
        appsink = self._appsink
        bus = self._pipeline.get_bus() if self._pipeline is not None else None

        while not self._stop.is_set() and appsink is not None:
            if bus is not None:
                mensaje = bus.timed_pop_filtered(0, gst.MessageType.ERROR)
                if mensaje is not None:
                    error, _ = mensaje.parse_error()
                    log.error("Error de captura: %s", error.message)
                    if self._on_error is not None:
                        self._on_error(_friendly_error(error.message))
                    return

            sample = appsink.try_pull_sample(100 * gst.MSECOND)
            if sample is None:
                continue

            buffer = sample.get_buffer()
            ok, info = buffer.map(gst.MapFlags.READ)
            if not ok:
                continue
            try:
                # S16LE a float32 entre -1 y 1, que es lo que espera Silero.
                muestras = np.frombuffer(bytes(info.data), dtype=np.int16)
                bloque = muestras.astype(np.float32) / 32768.0
            finally:
                buffer.unmap(info)

            if self._on_audio is not None and len(bloque):
                self._on_audio(bloque)

    def stop(self) -> None:
        gst = require_gst()
        self._stop.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=2.0)
        self._thread = None
        if self._pipeline is not None:
            self._pipeline.set_state(gst.State.NULL)
            self._pipeline = None
        self._appsink = None
