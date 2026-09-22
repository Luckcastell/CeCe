"""Leer en voz alta lo que va apareciendo, y poder callar en seco.

Son dos hilos y no uno a propósito. Piper genera audio a algo más de tiempo
real, así que si el mismo hilo sintetizara y reprodujera, entre frase y frase
habría un silencio del tamaño de la frase siguiente. Sintetizando mientras suena
la anterior, la voz sale corrida.

Los avisos salen por callbacks planos, que llegan desde estos hilos: la interfaz
tiene que reenviarlos al suyo con `GLib.idle_add`.
"""

from __future__ import annotations

import dataclasses
import logging
import queue
import threading
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from ce_ce.core.audio.player import AudioPlayer, PlaybackError
from ce_ce.core.lectura.velocidad import VELOCIDAD_POR_DEFECTO, length_scale_de
from ce_ce.core.speech.models import SpeechOptions
from ce_ce.core.speech.synthesizer import SpeechCancelled, SpeechError, SpeechSynthesizer

log = logging.getLogger(__name__)

# Cuántos audios se pueden tener listos por delante. Con más, callar tardaría en
# notarse porque habría trabajo ya hecho esperando; con menos, se oirían huecos.
AUDIOS_POR_DELANTE = 2


class LectorEnVozAlta:
    """Cola de frases que se sintetizan y se reproducen en orden."""

    def __init__(
        self,
        sintetizador: SpeechSynthesizer,
        opciones: SpeechOptions,
        reproductor: AudioPlayer | None = None,
    ) -> None:
        self._sintetizador = sintetizador
        self._reproductor = reproductor or AudioPlayer()

        self._velocidad = VELOCIDAD_POR_DEFECTO
        self._opciones = dataclasses.replace(
            opciones, length_scale=length_scale_de(self._velocidad)
        )
        # A qué velocidad se generó lo que está sonando. Hace falta para saber
        # cuánto hay que acelerarlo si la velocidad cambia a mitad de la frase.
        self._velocidad_en_curso = self._velocidad

        self._textos: queue.Queue[str | None] = queue.Queue()
        self._audios: queue.Queue[tuple[Path, float] | None] = queue.Queue(
            maxsize=AUDIOS_POR_DELANTE
        )
        self._temporales: TemporaryDirectory[str] | None = None
        self._contador = 0

        self._cortar = threading.Event()
        self._fin_de_audio = threading.Event()
        self._cerrado = False
        self._lock = threading.RLock()
        self._pendientes = 0

        self._on_estado: Callable[[bool], None] | None = None
        self._on_error: Callable[[str], None] | None = None

        self._hilo_sintesis: threading.Thread | None = None
        self._hilo_reproduccion: threading.Thread | None = None

    # ---- configuración ---------------------------------------------------

    def set_callbacks(
        self,
        on_estado: Callable[[bool], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        self._on_estado = on_estado
        self._on_error = on_error

    def fijar_velocidad(self, velocidad: float) -> None:
        """Cambia la velocidad, incluida la de la frase que esté sonando.

        Lo nuevo se genera ya a la velocidad pedida, que es como mejor suena.
        Lo que está sonando —y lo que se generó por adelantado— se ajusta al
        vuelo en la reproducción: esperar a la frase siguiente haría que mover
        el control pareciera no hacer nada.
        """
        self._velocidad = velocidad
        self._opciones = dataclasses.replace(
            self._opciones, length_scale=length_scale_de(velocidad)
        )
        self._reproductor.set_rate(velocidad / self._velocidad_en_curso)

    def fijar_salida(self, salida: str) -> None:
        """Por dónde suena lo que venga (propio de Ce.Ce). Lo que suena, se corta."""
        self.callar()
        self._reproductor.salida = salida

    @property
    def esta_leyendo(self) -> bool:
        with self._lock:
            return self._pendientes > 0

    # ---- uso -------------------------------------------------------------

    def encolar(self, texto: str) -> None:
        """Suma una frase a la cola. Arranca los hilos la primera vez."""
        limpio = texto.strip()
        if not limpio or self._cerrado:
            return
        self._arrancar()
        self._cortar.clear()
        with self._lock:
            estaba_callado = self._pendientes == 0
            self._pendientes += 1
        self._textos.put(limpio)
        if estaba_callado:
            self._avisar_estado(True)

    def callar(self) -> None:
        """Corta lo que esté sonando y tira lo que quede por leer."""
        self._cortar.set()
        _vaciar(self._textos)
        for pendiente in _vaciar(self._audios):
            if isinstance(pendiente, tuple):
                pendiente[0].unlink(missing_ok=True)
        self._reproductor.stop()
        self._fin_de_audio.set()
        with self._lock:
            self._pendientes = 0
        self._avisar_estado(False)

    def cerrar(self) -> None:
        """Deja de leer y termina los hilos. La instancia no se usa más."""
        self._cerrado = True
        self.callar()
        self._textos.put(None)
        for hilo in (self._hilo_sintesis, self._hilo_reproduccion):
            if hilo is not None and hilo is not threading.current_thread():
                hilo.join(timeout=3.0)
        if self._temporales is not None:
            self._temporales.cleanup()
            self._temporales = None

    # ---- hilos -----------------------------------------------------------

    def _arrancar(self) -> None:
        if self._hilo_sintesis is not None:
            return
        self._temporales = TemporaryDirectory(prefix="ce-ce-lectura-")
        self._hilo_sintesis = threading.Thread(
            target=self._sintetizar_sin_parar, name="ce-ce-sintesis", daemon=True
        )
        self._hilo_reproduccion = threading.Thread(
            target=self._reproducir_sin_parar, name="ce-ce-reproduccion", daemon=True
        )
        self._hilo_sintesis.start()
        self._hilo_reproduccion.start()

    def _sintetizar_sin_parar(self) -> None:
        while True:
            texto = self._textos.get()
            if texto is None:
                self._audios.put(None)
                return
            if self._cortar.is_set():
                self._descontar()
                continue
            try:
                velocidad = self._velocidad
                self._audios.put((self._sintetizar(texto), velocidad))
            except SpeechCancelled:
                self._descontar()
            except SpeechError as error:
                log.warning("No se pudo leer en voz alta: %s", error)
                self._descontar()
                self._avisar_error(str(error))

    def _sintetizar(self, texto: str) -> Path:
        assert self._temporales is not None
        self._contador += 1
        destino = Path(self._temporales.name) / f"frase-{self._contador:04}.wav"
        self._sintetizador.synthesize(
            texto, destino, self._opciones, should_cancel=self._cortar.is_set
        )
        return destino

    def _reproducir_sin_parar(self) -> None:
        self._reproductor.set_callbacks(
            on_finished=self._fin_de_audio.set,
            on_error=self._al_fallar_la_reproduccion,
        )
        while True:
            pendiente = self._audios.get()
            if pendiente is None:
                return
            audio, velocidad = pendiente
            try:
                if not self._cortar.is_set():
                    self._velocidad_en_curso = velocidad
                    self._reproducir(audio, self._velocidad / velocidad)
            finally:
                audio.unlink(missing_ok=True)
                self._descontar()

    def _reproducir(self, audio: Path, rate: float) -> None:
        self._fin_de_audio.clear()
        try:
            self._reproductor.play(audio, rate)
        except PlaybackError as error:
            log.warning("No se pudo reproducir: %s", error)
            self._avisar_error(str(error))
            return
        # Con espera acotada: si el aviso de fin no llegara, la cola entera se
        # quedaría trabada y no se volvería a oír nada.
        self._fin_de_audio.wait(timeout=120.0)
        self._reproductor.stop()

    def _al_fallar_la_reproduccion(self, mensaje: str) -> None:
        self._fin_de_audio.set()
        self._avisar_error(mensaje)

    # ---- avisos ----------------------------------------------------------

    def _descontar(self) -> None:
        with self._lock:
            self._pendientes = max(0, self._pendientes - 1)
            quedan = self._pendientes
        if quedan == 0:
            self._avisar_estado(False)

    def _avisar_estado(self, leyendo: bool) -> None:
        if self._on_estado is not None:
            self._on_estado(leyendo)

    def _avisar_error(self, mensaje: str) -> None:
        if self._on_error is not None:
            self._on_error(mensaje)


def _vaciar(cola: queue.Queue) -> list[object]:  # type: ignore[type-arg]
    """Saca todo lo que haya sin bloquear y devuelve lo sacado."""
    sacado: list[object] = []
    while True:
        try:
            sacado.append(cola.get_nowait())
        except queue.Empty:
            return sacado
