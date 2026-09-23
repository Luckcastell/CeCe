"""El puente entre la voz de Cece y la ventana.

Tres cosas que la ventana no puede hacer sola: cargar Piper (un segundo, y
no en el hilo de la interfaz), armar el lector con la salida elegida, y
enterarse de que se conectaron o se apagaron los auriculares. Para lo último se
deja un `DeviceMonitor` de GStreamer andando, con su bus en el bucle de GLib.

Lo que decide qué se lee está en el core (`core/voz.py`); acá sólo se le da un
lector de verdad.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402

from ce_ce.core.audio.devices import (  # noqa: E402
    SINK_CLASS,
    Salida,
    _properties_to_dict,
    salida_desde_propiedades,
)
from ce_ce.core.audio.player import AudioPlayer  # noqa: E402
from ce_ce.core.config import Config  # noqa: E402
from ce_ce.core.lectura.lector import LectorEnVozAlta  # noqa: E402
from ce_ce.core.speech.factory import create_synthesizer  # noqa: E402
from ce_ce.core.speech.models import SpeechOptions  # noqa: E402
from ce_ce.core.speech.synthesizer import SpeechError  # noqa: E402
from ce_ce.core.voz import VozDeCece  # noqa: E402
from ce_ce.sysint import pipewire  # noqa: E402
from ce_ce.sysint.pipewire import puertos_activos  # noqa: E402

log = logging.getLogger(__name__)

# Lo que se guarda mientras la voz todavía se carga: las primeras frases son
# las que más interesan, y la carga dura un segundo.
FRASES_EN_ESPERA = 8


class _LectorQueSeCarga:
    """Hace de lector mientras el de verdad se carga, y después le pasa todo."""

    def __init__(self) -> None:
        self.real: LectorEnVozAlta | None = None
        self._en_espera: list[str] = []
        self._candado = threading.Lock()

    @property
    def esta_leyendo(self) -> bool:
        real = self.real
        return real.esta_leyendo if real is not None else bool(self._en_espera)

    def encolar(self, texto: str) -> None:
        with self._candado:
            if self.real is None:
                self._en_espera = (self._en_espera + [texto])[-FRASES_EN_ESPERA:]
                return
        self.real.encolar(texto)

    def callar(self) -> None:
        with self._candado:
            self._en_espera = []
        if self.real is not None:
            self.real.callar()

    def listo(self, real: LectorEnVozAlta) -> None:
        with self._candado:
            self.real, pendientes, self._en_espera = real, self._en_espera, []
        for texto in pendientes:
            real.encolar(texto)


class ControlDeVoz:
    def __init__(
        self,
        config: Config,
        al_cambiar: Callable[[], None],
        al_fallar: Callable[[str], None],
    ) -> None:
        # Los dos avisos llegan en el hilo de la interfaz.
        self._al_cambiar = al_cambiar
        self._al_fallar = al_fallar
        self._config = config
        self.leyendo = False
        self.salidas: list[Salida] = []
        self._lector = _LectorQueSeCarga()
        self.voz = VozDeCece(
            self._lector,
            activa=config.voz.leer,
            salida_disponible=self.salida_disponible,
            callar_si_falta=config.audio.si_falta_la_salida == "callar",
            al_faltar_la_salida=lambda: GLib.idle_add(self._avisar_falta),
        )
        # Una salida que pisa a la configurada mientras dura la cancelación de eco.
        self._salida_forzada = ""
        self._monitor: Gst.DeviceMonitor | None = None
        self._vigilar_salidas()
        self._preparar()

    # --- Lo que muestra la ventana ------------------------------------------------

    @property
    def salida_elegida(self) -> str:
        return self._salida_forzada or self._config.audio.salida

    def forzar_salida(self, nombre: str) -> None:
        """Hace sonar a Cece por otra salida (la de la cancelación de eco). Vacío, vuelve."""
        if nombre == self._salida_forzada:
            return
        self._salida_forzada = nombre
        real = self._lector.real
        if real is not None:
            real.fijar_salida(self.salida_elegida)
        self._al_cambiar()

    def por_auriculares(self) -> bool:
        """Si lo que dice Cece va a unos auriculares y no llega al micrófono.

        Se mira la etiqueta, que ya trae el puerto activo («Audio Interno ·
        Auriculares»). No es infalible —un parlante llamado «headset» mentiría—,
        pero es lo único que dice PipeWire, y errar de más sólo cuesta levantar
        una cancelación de eco que no hacía falta.
        """
        # La elegida en Preferencias, no la del cancelador de eco: esa nunca
        # parece de auriculares, y la cancelación no se apagaba al elegirlos.
        elegida = self._config.audio.salida
        salida = next((s for s in self.salidas if s.nombre == elegida), None)
        if salida is None and not elegida:
            # La predeterminada del sistema: la primera de la lista no sirve
            # para adivinarla, así que se supone lo peor (parlantes).
            return False
        etiqueta = (salida.etiqueta if salida is not None else "").casefold()
        return any(p in etiqueta for p in ("auricular", "headphone", "headset", "earbud"))

    def salida_disponible(self) -> bool:
        """Vacía es la predeterminada, que siempre está."""
        if self._salida_forzada:
            # La del cancelador de eco: recién creada, y el monitor puede tardar
            # en verla. Quien la impuso ya comprobó que el nodo existe.
            return True
        elegida = self.salida_elegida
        return not elegida or any(s.nombre == elegida for s in self.salidas)

    def etiqueta_de_salida(self) -> str:
        elegida = self.salida_elegida
        if not elegida:
            return "Salida predeterminada"
        salida = next((s for s in self.salidas if s.nombre == elegida), None)
        return salida.etiqueta if salida is not None else "Salida desconectada"

    # --- Lo que cambia la ventana ---------------------------------------------------

    def aplicar(self, config: Config) -> None:
        """La configuración cambió (preferencias): se ajusta lo que haga falta."""
        anterior, self._config = self._config, config
        self.voz.activa = config.voz.leer
        self.voz.callar_si_falta = config.audio.si_falta_la_salida == "callar"
        if not config.voz.leer:
            self.voz.callar()
        real = self._lector.real
        if config.voz.voz != anterior.voz.voz or real is None:
            self._rehacer()
            return
        if config.audio.salida != anterior.audio.salida:
            real.fijar_salida(config.audio.salida)
        if config.voz.velocidad != anterior.voz.velocidad:
            real.fijar_velocidad(config.voz.velocidad)

    def probar(self) -> None:
        """Una frase de prueba por la salida elegida, aunque la lectura esté apagada."""
        if not self.salida_disponible() and self.voz.callar_si_falta:
            self._avisar_falta()
            return
        self._lector.callar()
        self._lector.encolar("Hola, soy Cece. Así sueno por esta salida.")

    def cerrar(self) -> None:
        if self._monitor is not None:
            self._monitor.stop()
        if self._lector.real is not None:
            self._lector.real.cerrar()

    # --- Internos -------------------------------------------------------------

    def _preparar(self) -> None:
        opciones = SpeechOptions(voice=self._config.voz.voz)
        salida = self._config.audio.salida
        velocidad = self._config.voz.velocidad

        def cargar() -> None:
            try:
                sintetizador = create_synthesizer()
                sintetizador.warm_up(opciones)
            except SpeechError as error:
                GLib.idle_add(self._al_fallar, str(error))
                return
            lector = LectorEnVozAlta(sintetizador, opciones, AudioPlayer(salida))
            lector.fijar_velocidad(velocidad)
            lector.set_callbacks(
                on_estado=lambda leyendo: GLib.idle_add(self._cambio_de_lectura, leyendo),
                on_error=lambda mensaje: GLib.idle_add(self._al_fallar, mensaje),
            )
            self._lector.listo(lector)

        threading.Thread(target=cargar, name="voz-carga", daemon=True).start()

    def _rehacer(self) -> None:
        """Otra voz: se rehace el lector entero (lección de Cece Personalizada)."""
        viejo = self._lector.real
        self._lector = _LectorQueSeCarga()
        self.voz._lector = self._lector  # noqa: SLF001
        if viejo is not None:
            threading.Thread(target=viejo.cerrar, daemon=True).start()
        self._preparar()

    def _cambio_de_lectura(self, leyendo: bool) -> bool:
        self.leyendo = leyendo
        self._al_cambiar()
        return False

    def _avisar_falta(self) -> bool:
        self._al_fallar(
            f"«{self.etiqueta_de_salida()}»: la salida elegida no está conectada, "
            "así que Cece sigue por escrito."
        )
        return False

    def _vigilar_salidas(self) -> None:
        try:
            Gst.init(None)
            monitor = Gst.DeviceMonitor.new()
            monitor.add_filter(SINK_CLASS, None)
            monitor.get_bus().add_watch(GLib.PRIORITY_DEFAULT, self._al_mensaje_del_monitor)
            if not monitor.start():
                raise RuntimeError("el monitor no arrancó")
        except Exception as error:  # sin monitor, se sigue: sólo no hay avisos
            log.warning("No se pueden vigilar las salidas de audio: %s", error)
            return
        self._monitor = monitor
        self._leer_salidas()

    def _al_mensaje_del_monitor(self, _bus: Gst.Bus, mensaje: Gst.Message) -> bool:
        # Enchufar unos auriculares con cable no agrega un dispositivo: cambia el
        # puerto del que ya está («DEVICE_CHANGED»).
        if mensaje.type in (
            Gst.MessageType.DEVICE_ADDED,
            Gst.MessageType.DEVICE_REMOVED,
            Gst.MessageType.DEVICE_CHANGED,
        ):
            self._leer_salidas()
            self._al_cambiar()
        return True

    def refrescar(self) -> None:
        """Vuelve a leer las salidas (al abrir Preferencias, por ejemplo)."""
        self._leer_salidas()
        self._al_cambiar()

    def _leer_salidas(self) -> None:
        nodos = pipewire.dispositivos()
        if nodos is not None:
            self.salidas = [Salida(n.nombre, n.etiqueta) for n in nodos if n.es_salida]
            return
        # Sin pw-dump, lo que diga el monitor de GStreamer.
        if self._monitor is None:
            return
        vistas: dict[str, Salida] = {}
        puertos = puertos_activos()
        for dispositivo in self._monitor.get_devices() or []:
            salida = salida_desde_propiedades(
                _properties_to_dict(dispositivo.get_properties()), dispositivo.get_display_name()
            )
            if salida is not None:
                if salida.nombre in puertos:
                    salida = Salida(salida.nombre, f"{salida.etiqueta} · {puertos[salida.nombre]}")
                vistas.setdefault(salida.nombre, salida)
        self.salidas = sorted(vistas.values(), key=lambda s: s.etiqueta.lower())
