"""El puente entre el dictado y la ventana (fases 4 y 5).

Carga Whisper en segundo plano al abrir —la primera frase si no tardaría cuatro
segundos en vez de uno y medio—, abre el micrófono elegido y entrega cada frase
transcripta en el hilo de la interfaz. Lo que se hace con esa frase (mandarla o
dejarla en la caja para revisar) lo decide la ventana.

El micrófono elegido tiene que estar: con un destino que no existe, PipeWire
graba del predeterminado sin avisar, y dictarle a un micrófono que no es el que
uno cree es peor que un aviso.

En **escucha continua** (Fase 5) el micrófono queda abierto y cada frase pasa
por `core/despertar.py`: si empieza llamándola, lo que sigue es el pedido; si
no, se descarta. Llamarla sin pedir nada («Cece») la deja esperando la frase
siguiente. Y apenas se oye una voz, se avisa: es lo que permite cortarla
mientras habla.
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
from ce_ce.core.despertar import PISTA_PARA_WHISPER, pedido  # noqa: E402
from ce_ce.core.dictation.models import (  # noqa: E402
    DictatedSegment,
    DictationOptions,
    DictationState,
)
from ce_ce.core.dictation.service import DictationService  # noqa: E402
from ce_ce.core.transcribe.factory import create_engine  # noqa: E402
from ce_ce.core.transcribe.models import TranscriptionOptions  # noqa: E402
from ce_ce.sysint import pipewire  # noqa: E402
from ce_ce.sysint.energia import a_bateria  # noqa: E402
from ce_ce.sysint.pipewire import puertos_activos  # noqa: E402

# Cada cuánto se mira si se desenchufó, con la escucha continua prendida.
SEGUNDOS_ENTRE_MIRADAS_A_LA_BATERIA = 30

log = logging.getLogger(__name__)


# Si empezaron a hablar, cuánto se le da a la frase para terminar.
ESPERA_MIENTRAS_HABLA_S = 20


class ControlDeDictado:
    def __init__(
        self,
        config: Config,
        al_texto: Callable[[str], None],
        al_cambiar: Callable[[], None],
        al_fallar: Callable[[str], None],
        al_oir_una_voz: Callable[[], None] = lambda: None,
        al_despertar: Callable[[], None] = lambda: None,
        al_no_pidieron_nada: Callable[[], None] = lambda: None,
    ) -> None:
        # Los tres avisos llegan en el hilo de la interfaz.
        self._al_texto = al_texto
        self._al_cambiar = al_cambiar
        self._al_fallar = al_fallar
        self._al_oir_una_voz = al_oir_una_voz
        # La llamaron por su nombre (la ventana aparece), y la llamaron sola y
        # después no dijeron nada (la ventana se vuelve a esconder).
        self._al_despertar = al_despertar
        self._al_no_pidieron_nada = al_no_pidieron_nada
        self._espera = 0
        self._config = config
        self._motor = create_engine()
        self._servicio = DictationService(self._motor)
        self._servicio.set_callbacks(
            on_state=lambda estado: GLib.idle_add(self._cambio_de_estado, estado),
            on_segment=lambda segmento: GLib.idle_add(self._frase, segmento),
            on_error=lambda mensaje: GLib.idle_add(self._error, mensaje),
            on_speech=lambda: GLib.idle_add(self._empezaron_a_hablar),
        )
        self.escuchando = False
        # Escucha continua: el micrófono queda abierto esperando que la llamen.
        self.continua = False
        self._esperando_el_pedido = False
        self._vigilancia = 0
        # Un micrófono que pisa al configurado mientras dura la cancelación de eco.
        self._microfono_forzado = ""
        self._precargar()
        if config.dictado.escucha_continua:
            # No acá: encenderla avisa, y quien nos está construyendo (la
            # ventana) todavía no tiene dónde mostrar un aviso. Se hace apenas
            # el bucle de la interfaz queda libre.
            GLib.idle_add(self._encender_al_arrancar)

    def _encender_al_arrancar(self) -> bool:
        self.encender_continua(True)
        return False

    # --- Lo que usa la ventana --------------------------------------------------

    @property
    def dormida(self) -> bool:
        """Escuchando de fondo, esperando que la llamen por su nombre."""
        return self.continua and not self._esperando_el_pedido

    def alternar(self) -> None:
        if self.continua:
            # Con la escucha continua prendida, el botón es «te hablo ahora»:
            # lo que se diga vale como pedido, sin nombrarla.
            self._esperando_el_pedido = not self._esperando_el_pedido
            self._dejar_de_esperar()
            self._al_cambiar()
            return
        if self.escuchando:
            self.detener()
        else:
            self.empezar()

    def encender_continua(self, encender: bool) -> None:
        """Prende o apaga la escucha continua; el micrófono queda abierto o se cierra."""
        if encender and self._config.dictado.apagar_con_bateria and a_bateria():
            self._al_fallar(
                "Con la batería, la escucha continua queda apagada: el micrófono "
                "abierto la gasta y la computadora va más lenta. Se cambia en Preferencias."
            )
            encender = False
        self.continua = encender
        self._esperando_el_pedido = False
        self._dejar_de_esperar()
        if encender:
            self.empezar()
            self._vigilar_la_bateria()
        else:
            self.detener()
            self._dejar_de_vigilar()
        self._al_cambiar()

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
            # Siempre, no sólo en escucha continua: medido, no empeora el
            # dictado normal (baja el error de 38 % a 32 %) y nunca mete el
            # nombre donde no va.
            initial_prompt=PISTA_PARA_WHISPER,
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
        self._esperando_el_pedido = False
        self._al_cambiar()

    def aplicar(self, config: Config) -> None:
        anterior, self._config = self._config, config
        if config.dictado.modelo != anterior.dictado.modelo:
            self._precargar()
        cambio_de_microfono = config.audio.microfono != anterior.audio.microfono
        if self.escuchando and cambio_de_microfono:
            self.detener()
        if config.dictado.escucha_continua != self.continua:
            self.encender_continua(config.dictado.escucha_continua)
        elif self.continua and cambio_de_microfono:
            self.encender_continua(True)

    def microfonos(self) -> list[AudioDevice]:
        """Los conectados, con el puerto activo en el nombre («· Micrófono interno»).

        De `pw-dump`, que es lo de este instante; si no está, del monitor de
        GStreamer.
        """
        nodos = pipewire.dispositivos()
        if nodos is not None:
            return [
                AudioDevice(n.nombre, n.nombre, n.etiqueta, DeviceKind.MICROPHONE)
                for n in nodos
                if not n.es_salida
            ]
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
        self._dejar_de_vigilar()
        if self.escuchando:
            self._servicio.stop()

    # --- Internos -------------------------------------------------------------

    def forzar_microfono(self, nombre: str) -> None:
        """Graba de otro micrófono (el sin eco). Vacío, vuelve al configurado."""
        if nombre == self._microfono_forzado:
            return
        self._microfono_forzado = nombre
        if self.escuchando:
            estaba_continua, esperando = self.continua, self._esperando_el_pedido
            self.detener()
            self.continua = estaba_continua
            self.empezar()
            self._esperando_el_pedido = esperando
            self._al_cambiar()

    def _microfono(self) -> AudioDevice | None:
        """El elegido si está conectado; vacío es el predeterminado del sistema."""
        elegido = self._microfono_forzado or self._config.audio.microfono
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
        texto = segmento.text.strip()
        if not texto:
            if self._espera:  # era ruido: se sigue esperando, lo de siempre
                self._esperar(self._config.dictado.espera_del_pedido)
            return False
        if not self.continua or self._esperando_el_pedido:
            self._esperando_el_pedido = False
            self._dejar_de_esperar()
            self._al_texto(texto)
            self._al_cambiar()
            return False
        # Escucha continua: sólo cuenta lo que empieza llamándola.
        lo_pedido = pedido(texto)
        if lo_pedido is None:
            log.debug("No la llamaron: %r", texto)
            return False
        self._al_despertar()
        if lo_pedido:
            self._al_texto(lo_pedido)
        else:
            # La llamaron y no pidieron nada: la frase que siga es el pedido,
            # si llega en unos segundos.
            self._esperando_el_pedido = True
            # Cuánto, en Preferencias (`dictado.espera_del_pedido`).
            self._esperar(self._config.dictado.espera_del_pedido)
        self._al_cambiar()
        return False

    def _esperar(self, segundos: int) -> None:
        self._dejar_de_esperar()
        self._espera = GLib.timeout_add_seconds(segundos, self._se_vencio_la_espera)

    def _dejar_de_esperar(self) -> None:
        if self._espera:
            GLib.source_remove(self._espera)
            self._espera = 0

    def _se_vencio_la_espera(self) -> bool:
        self._espera = 0
        if self.continua and self._esperando_el_pedido:
            self._esperando_el_pedido = False
            self._al_cambiar()
            self._al_no_pidieron_nada()
        return False

    def _empezaron_a_hablar(self) -> bool:
        """Alguien habló: si Cece estaba hablando, la ventana la corta."""
        if self._espera:
            # Está diciendo el pedido: se le da tiempo a terminar la frase.
            self._esperar(ESPERA_MIENTRAS_HABLA_S)
        self._al_oir_una_voz()
        return False

    def _vigilar_la_bateria(self) -> None:
        if self._vigilancia or not self._config.dictado.apagar_con_bateria:
            return
        self._vigilancia = GLib.timeout_add_seconds(
            SEGUNDOS_ENTRE_MIRADAS_A_LA_BATERIA, self._mirar_la_bateria
        )

    def _dejar_de_vigilar(self) -> None:
        if self._vigilancia:
            GLib.source_remove(self._vigilancia)
            self._vigilancia = 0

    def _mirar_la_bateria(self) -> bool:
        if not self.continua or not self._config.dictado.apagar_con_bateria:
            self._vigilancia = 0
            return False
        if a_bateria():
            self._vigilancia = 0
            self.encender_continua(False)
            self._al_fallar("Se desenchufó: la escucha continua se apagó para ahorrar batería.")
            return False
        return True

    def _error(self, mensaje: str) -> bool:
        self.escuchando = False
        self._al_fallar(mensaje)
        self._al_cambiar()
        return False
