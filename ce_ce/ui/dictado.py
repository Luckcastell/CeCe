"""El puente entre el dictado y la ventana (Fase 4).

Carga Whisper en segundo plano al abrir —la primera frase si no tardaría cuatro
segundos en vez de uno y medio—, abre el micrófono elegido y entrega cada frase
transcripta en el hilo de la interfaz. Lo que se hace con esa frase (mandarla o
dejarla en la caja para revisar) lo decide la ventana.

El micrófono elegido tiene que estar: con un destino que no existe, PipeWire
graba del predeterminado sin avisar, y dictarle a un micrófono que no es el que
uno cree es peor que un aviso.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib  # noqa: E402

from ce_ce.core.audio.devices import (  # noqa: E402
    AudioDevice,
    DeviceKind,
    find_by_target,
    list_devices,
)
from ce_ce.core.config import Config  # noqa: E402
from ce_ce.core.dictation.models import (  # noqa: E402
    DictatedSegment,
    DictationOptions,
    DictationState,
)
from ce_ce.core.dictation.service import DictationService  # noqa: E402
from ce_ce.core.transcribe.factory import create_engine  # noqa: E402
from ce_ce.core.transcribe.models import TranscriptionOptions  # noqa: E402
from ce_ce.sysint.pipewire import puertos_activos  # noqa: E402

log = logging.getLogger(__name__)


class ControlDeDictado:
    def __init__(
        self,
        config: Config,
        al_texto: Callable[[str], None],
        al_cambiar: Callable[[], None],
        al_fallar: Callable[[str], None],
    ) -> None:
        # Los tres avisos llegan en el hilo de la interfaz.
        self._al_texto = al_texto
        self._al_cambiar = al_cambiar
        self._al_fallar = al_fallar
        self._config = config
        self._motor = create_engine()
        self._servicio = DictationService(self._motor)
        self._servicio.set_callbacks(
            on_state=lambda estado: GLib.idle_add(self._cambio_de_estado, estado),
            on_segment=lambda segmento: GLib.idle_add(self._frase, segmento),
            on_error=lambda mensaje: GLib.idle_add(self._error, mensaje),
        )
        self.escuchando = False
        self._precargar()

    # --- Lo que usa la ventana --------------------------------------------------

    def alternar(self) -> None:
        if self.escuchando:
            self.detener()
        else:
            self.empezar()

    def empezar(self) -> None:
        microfono = self._microfono()
        if microfono is None:
            self._al_fallar(
                "El micrófono elegido no está conectado. Elegí otro en Preferencias "
                "o volvé a conectarlo."
            )
            return
        opciones = DictationOptions(
            model=self._config.dictado.modelo,
            language="es",
            silence_ms=self._config.dictado.silencio_ms,
        )
        try:
            self._servicio.start(microfono, opciones)
        except Exception as error:
            log.exception("No se pudo abrir el micrófono")
            self._al_fallar(f"No se pudo abrir el micrófono: {error}")
            return
        self.escuchando = True
        self._al_cambiar()

    def detener(self) -> None:
        if self.escuchando:
            self._servicio.stop()
        self.escuchando = False
        self._al_cambiar()

    def aplicar(self, config: Config) -> None:
        anterior, self._config = self._config, config
        if config.dictado.modelo != anterior.dictado.modelo:
            self._precargar()
        cambio_de_microfono = config.audio.microfono != anterior.audio.microfono
        if self.escuchando and cambio_de_microfono:
            self.detener()

    def microfonos(self) -> list[AudioDevice]:
        """Los conectados, con el puerto activo en el nombre («· Micrófono interno»)."""
        try:
            dispositivos = [d for d in list_devices() if d.kind is DeviceKind.MICROPHONE]
        except Exception as error:
            log.warning("No se pudieron listar los micrófonos: %s", error)
            return []
        puertos = puertos_activos()
        return [
            AudioDevice(d.target, d.name, f"{d.label} · {puertos[d.name]}", d.kind)
            if d.name in puertos
            else d
            for d in dispositivos
        ]

    def cerrar(self) -> None:
        if self.escuchando:
            self._servicio.stop()

    # --- Internos -------------------------------------------------------------

    def _microfono(self) -> AudioDevice | None:
        """El elegido si está conectado; vacío es el predeterminado del sistema."""
        elegido = self._config.audio.microfono
        if not elegido:
            return AudioDevice("", "", "Micrófono predeterminado", DeviceKind.MICROPHONE)
        encontrado = find_by_target(self.microfonos(), elegido)
        if encontrado is None:
            return None
        # Por nombre de nodo, que es estable; el serial cambia entre sesiones.
        return AudioDevice(encontrado.name, encontrado.name, encontrado.label, encontrado.kind)

    def _precargar(self) -> None:
        opciones = TranscriptionOptions(model=self._config.dictado.modelo, language="es")

        def cargar() -> None:
            try:
                self._motor.precargar(opciones)
            except Exception as error:
                log.warning("No se pudo precargar Whisper: %s", error)

        threading.Thread(target=cargar, name="whisper-carga", daemon=True).start()

    def _cambio_de_estado(self, estado: DictationState) -> bool:
        escuchando = estado in (DictationState.LISTENING, DictationState.TRANSCRIBING)
        if escuchando != self.escuchando and estado is DictationState.IDLE:
            self.escuchando = False
            self._al_cambiar()
        return False

    def _frase(self, segmento: DictatedSegment) -> bool:
        if not segmento.is_empty:
            self._al_texto(segmento.text.strip())
        return False

    def _error(self, mensaje: str) -> bool:
        self.escuchando = False
        self._al_fallar(mensaje)
        self._al_cambiar()
        return False
