"""Reproducción de archivos de audio con GStreamer.

Se apoya en `playbin`, que negocia solo el formato del archivo, y sigue el mismo
patrón que el grabador: el bus se sondea desde un hilo propio y los avisos salen
por callbacks, sin conocer la interfaz.

Diverge del de MultiHerramientaLinux en una cosa: sabe cambiar la velocidad de
lo que ya está sonando. Y en Ce.Ce, en otra: sabe **por dónde** sonar
(`salida`, el `node.name` de PipeWire), para que Cece hable por unos
auriculares mientras el resto de la computadora usa los parlantes. Lo de la
velocidad hace falta porque la lectura es larga y subirla a mitad de un párrafo
tiene que notarse enseguida, no en la frase siguiente.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ce_ce.core.audio.gst import require_gst

log = logging.getLogger(__name__)


class PlaybackError(Exception):
    """No se pudo reproducir. Lleva un mensaje accionable."""


class AudioPlayer:
    """Reproduce un archivo cada vez.

    Llamar a `play` con otro archivo detiene el anterior: no tiene sentido oír
    dos cosas a la vez desde el mismo panel.
    """

    def __init__(self, salida: str = "") -> None:
        # Vacío: la salida predeterminada del sistema.
        self.salida = salida
        self._pipeline: Any = None
        self._rate = 1.0
        self._bus_thread: threading.Thread | None = None
        self._stop_bus = threading.Event()
        self._lock = threading.RLock()
        self._on_finished: Callable[[], None] | None = None
        self._on_error: Callable[[str], None] | None = None

    def set_callbacks(
        self,
        on_finished: Callable[[], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        self._on_finished = on_finished
        self._on_error = on_error

    @property
    def is_playing(self) -> bool:
        return self._pipeline is not None

    def play(self, path: Path, rate: float = 1.0) -> None:
        if not path.exists():
            raise PlaybackError(f"No se encontró el archivo {path}.")

        with self._lock:
            self.stop()
            gst = require_gst()

            pipeline = gst.ElementFactory.make("playbin", "player")
            if pipeline is None:
                raise PlaybackError(
                    "Falta el elemento «playbin» de GStreamer. "
                    "Instalalo con: sudo apt install gstreamer1.0-plugins-base"
                )

            pipeline.set_property("uri", gst.filename_to_uri(str(path)))
            self._rate = rate
            if self.salida:
                sumidero = crear_sumidero(gst, self.salida)
                pipeline.set_property("audio-sink", sumidero)

            # `scaletempo` es lo que permite cambiar la velocidad sin que la voz
            # suba de tono y suene a dibujo animado. Si faltara, se reproduce
            # igual: se oye más agudo, pero se oye.
            filtro = gst.ElementFactory.make("scaletempo", "velocidad")
            if filtro is not None:
                pipeline.set_property("audio-filter", filtro)
            else:
                log.warning("Falta «scaletempo»: cambiar la velocidad va a alterar el tono.")
            self._pipeline = pipeline
            self._stop_bus.clear()
            self._bus_thread = threading.Thread(
                target=self._pump_bus, name="gst-player", daemon=True
            )
            self._bus_thread.start()

            if pipeline.set_state(gst.State.PLAYING) == gst.StateChangeReturn.FAILURE:
                self.stop()
                raise PlaybackError(f"No se pudo reproducir {path.name}.")

            if rate != 1.0:
                # Hay que esperar a que el pipeline esté armado: un seek antes de
                # eso se descarta en silencio y el audio sale a velocidad normal.
                pipeline.get_state(2 * gst.SECOND)
                self._buscar_con_velocidad(rate)

    def set_rate(self, rate: float) -> None:
        """Cambia la velocidad de lo que está sonando, sin cortarlo."""
        with self._lock:
            self._rate = rate
            if self._pipeline is not None:
                self._buscar_con_velocidad(rate)

    def _buscar_con_velocidad(self, rate: float) -> None:
        """Vuelve a arrancar desde donde va, ahora a otra velocidad."""
        gst = require_gst()
        pipeline = self._pipeline
        if pipeline is None:
            return
        conseguida, posicion = pipeline.query_position(gst.Format.TIME)
        if not conseguida:
            posicion = 0
        pipeline.seek(
            rate,
            gst.Format.TIME,
            gst.SeekFlags.FLUSH | gst.SeekFlags.ACCURATE,
            gst.SeekType.SET,
            posicion,
            gst.SeekType.NONE,
            0,
        )

    def stop(self) -> None:
        with self._lock:
            gst = require_gst()
            self._stop_bus.set()
            if self._bus_thread is not None and self._bus_thread is not threading.current_thread():
                self._bus_thread.join(timeout=2.0)
            self._bus_thread = None
            if self._pipeline is not None:
                self._pipeline.set_state(gst.State.NULL)
                self._pipeline = None

    def _pump_bus(self) -> None:
        gst = require_gst()
        pipeline = self._pipeline
        if pipeline is None:
            return
        bus = pipeline.get_bus()

        while not self._stop_bus.is_set():
            message = bus.timed_pop_filtered(
                100 * gst.MSECOND,
                gst.MessageType.EOS | gst.MessageType.ERROR,
            )
            if message is None:
                continue

            if message.type == gst.MessageType.EOS:
                self._stop_bus.set()
                if self._on_finished is not None:
                    self._on_finished()
            elif message.type == gst.MessageType.ERROR:
                error, debug = message.parse_error()
                log.error("Error al reproducir: %s (%s)", error.message, debug)
                self._stop_bus.set()
                if self._on_error is not None:
                    self._on_error(f"No se pudo reproducir el audio: {error.message}")


def crear_sumidero(gst: Any, salida: str) -> Any:
    """Un `pipewiresink` atado a esa salida.

    Ojo: si la salida no existe, PipeWire no falla, conecta con la
    predeterminada. Quien quiera callar cuando faltan los auriculares tiene que
    fijarse antes (`devices.hay_salida`).
    """
    sumidero = gst.ElementFactory.make("pipewiresink", "salida")
    if sumidero is None:
        raise PlaybackError(
            "Falta el elemento «pipewiresink» de GStreamer. "
            "Instalalo con: sudo apt install gstreamer1.0-pipewire"
        )
    sumidero.set_property("target-object", salida)
    return sumidero
