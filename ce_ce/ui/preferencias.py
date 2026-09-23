"""Las preferencias de la voz: si lee, con qué voz, a qué velocidad y por dónde.

Cada cambio se aplica en el acto y se guarda en `config.toml`: no hay botón de
aceptar. Quien abre el diálogo le pasa `al_cambiar`, que recibe la
configuración nueva.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from ce_ce.core.audio.devices import AudioDevice, DeviceKind  # noqa: E402
from ce_ce.core.config import Config  # noqa: E402
from ce_ce.core.despertar import PALABRA  # noqa: E402
from ce_ce.core.dictation.capture import MicrophoneStream  # noqa: E402
from ce_ce.core.dictation.modelos import MODELOS  # noqa: E402
from ce_ce.core.lectura.velocidad import (  # noqa: E402
    PASO_DE_VELOCIDAD,
    VELOCIDAD_MAXIMA,
    VELOCIDAD_MINIMA,
)
from ce_ce.core.speech.voices import SPANISH_VOICES  # noqa: E402
from ce_ce.ui.dictado import ControlDeDictado  # noqa: E402
from ce_ce.ui.voz import ControlDeVoz  # noqa: E402

# Cuánto dura la prueba del micrófono.
SEGUNDOS_DE_PRUEBA = 6

_RESPALDOS = (
    ("callar", "Callar y seguir por escrito"),
    ("predeterminada", "Usar la predeterminada"),
)


class PreferenciasDeVoz(Adw.PreferencesDialog):
    def __init__(
        self,
        config: Config,
        voz: ControlDeVoz,
        al_cambiar: Callable[[Config], None],
        dictado: ControlDeDictado | None = None,
    ) -> None:
        super().__init__(title="Preferencias", search_enabled=False)
        self._config = config
        self._al_cambiar = al_cambiar
        self._voz = voz
        pagina = Adw.PreferencesPage(title="Voz", icon_name="audio-speakers-symbolic")
        self.add(pagina)

        lectura = Adw.PreferencesGroup(title="Lectura en voz alta")
        pagina.add(lectura)
        self.leer = Adw.SwitchRow(title="Leer las respuestas de Cece", active=config.voz.leer)
        self.leer.connect("notify::active", lambda f, _p: self._voz_cambia(leer=f.get_active()))
        lectura.add(self.leer)

        self._voces = [v.key for v in SPANISH_VOICES]
        self.voz = Adw.ComboRow(
            title="Voz", model=Gtk.StringList.new([v.label for v in SPANISH_VOICES])
        )
        if config.voz.voz in self._voces:
            self.voz.set_selected(self._voces.index(config.voz.voz))
        self.voz.connect(
            "notify::selected",
            lambda f, _p: self._voz_cambia(voz=self._voces[f.get_selected()]),
        )
        lectura.add(self.voz)

        self.velocidad = Adw.SpinRow.new_with_range(
            VELOCIDAD_MINIMA, VELOCIDAD_MAXIMA, PASO_DE_VELOCIDAD
        )
        self.velocidad.set_title("Velocidad")
        self.velocidad.set_digits(1)
        self.velocidad.set_value(config.voz.velocidad)
        self.velocidad.connect(
            "notify::value", lambda f, _p: self._voz_cambia(velocidad=round(f.get_value(), 1))
        )
        lectura.add(self.velocidad)

        probar = Adw.ActionRow(title="Probar la voz", subtitle="Una frase por la salida elegida")
        boton = Gtk.Button(label="Probar", valign=Gtk.Align.CENTER)
        boton.connect("clicked", lambda _b: self._voz.probar())
        probar.add_suffix(boton)
        lectura.add(probar)

        salida = Adw.PreferencesGroup(
            title="Salida de audio",
            description=(
                "Por dónde habla Cece. El resto de la computadora sigue usando "
                "su salida de siempre.\n\nLos auriculares con cable de la notebook no "
                "son una salida aparte: comparten el «Audio Interno» con los "
                "parlantes, y al enchufarlos suena todo por ellos. Para que Cece hable "
                "por separado, usá auriculares Bluetooth o USB."
            ),
        )
        pagina.add(salida)
        self._salidas = [""] + [s.nombre for s in voz.salidas]
        etiquetas = ["Predeterminada del sistema"] + [s.etiqueta for s in voz.salidas]
        elegida = config.audio.salida
        if elegida and elegida not in self._salidas:
            # La elegida no está conectada ahora: se muestra igual, para no perderla.
            self._salidas.append(elegida)
            etiquetas.append(f"{elegida} (desconectada)")
        self.salida = Adw.ComboRow(title="Salida", model=Gtk.StringList.new(etiquetas))
        self.salida.set_selected(self._salidas.index(elegida))
        self.salida.connect(
            "notify::selected",
            lambda f, _p: self._audio_cambia(salida=self._salidas[f.get_selected()]),
        )
        salida.add(self.salida)

        self.respaldo = Adw.ComboRow(
            title="Si no está conectada",
            model=Gtk.StringList.new([texto for _, texto in _RESPALDOS]),
        )
        claves = [clave for clave, _ in _RESPALDOS]
        self.respaldo.set_selected(claves.index(config.audio.si_falta_la_salida))
        self.respaldo.connect(
            "notify::selected",
            lambda f, _p: self._audio_cambia(si_falta_la_salida=claves[f.get_selected()]),
        )
        salida.add(self.respaldo)

        self._prueba: MicrophoneStream | None = None
        self._nivel = 0.0
        if dictado is not None:
            self._armar_microfono(pagina, config, dictado)
        self.connect("closed", lambda _d: self._terminar_prueba())

    def _armar_microfono(
        self, pagina: Adw.PreferencesPage, config: Config, dictado: ControlDeDictado
    ) -> None:
        grupo = Adw.PreferencesGroup(
            title="Micrófono",
            description=(
                "Por dónde te escucha Cece. El de unos auriculares con cable enchufados a "
                "la notebook no es un micrófono aparte: el sistema lo elige solo al "
                "enchufarlos («Audio Interno»). Uno Bluetooth o USB sí aparece aparte."
            ),
        )
        pagina.add(grupo)
        microfonos = dictado.microfonos()
        self._microfonos = [""] + [m.name for m in microfonos]
        etiquetas = ["Micrófono predeterminado"] + [m.label for m in microfonos]
        elegido = config.audio.microfono
        if elegido and elegido not in self._microfonos:
            self._microfonos.append(elegido)
            etiquetas.append(f"{elegido} (desconectado)")
        self.microfono = Adw.ComboRow(title="Micrófono", model=Gtk.StringList.new(etiquetas))
        self.microfono.set_selected(self._microfonos.index(elegido))
        self.microfono.connect(
            "notify::selected",
            lambda f, _p: self._audio_cambia(microfono=self._microfonos[f.get_selected()]),
        )
        grupo.add(self.microfono)

        claves = [m.clave for m in MODELOS]
        self.modelo = Adw.ComboRow(
            title="Modelo de dictado",
            subtitle="Más grande entiende mejor, pero tarda más",
            model=Gtk.StringList.new([m.display for m in MODELOS]),
        )
        if config.dictado.modelo in claves:
            self.modelo.set_selected(claves.index(config.dictado.modelo))
        self.modelo.connect(
            "notify::selected",
            lambda f, _p: self._dictado_cambia(modelo=claves[f.get_selected()]),
        )
        grupo.add(self.modelo)

        self.continua = Adw.SwitchRow(
            title=f"Escuchar todo el tiempo y despertar al oír «{PALABRA}»",
            subtitle="Con el micrófono abierto también se la puede cortar hablándole encima",
            active=config.dictado.escucha_continua,
        )
        self.continua.connect(
            "notify::active", lambda f, _p: self._dictado_cambia(escucha_continua=f.get_active())
        )
        grupo.add(self.continua)

        self.con_bateria = Adw.SwitchRow(
            title="Apagarla al desenchufar",
            subtitle="A batería la computadora va unas tres veces más lenta",
            active=config.dictado.apagar_con_bateria,
        )
        self.con_bateria.connect(
            "notify::active", lambda f, _p: self._dictado_cambia(apagar_con_bateria=f.get_active())
        )
        grupo.add(self.con_bateria)

        self.eco = Adw.SwitchRow(
            title="Cancelar el eco cuando habla por parlantes",
            subtitle="Para que no se oiga a sí misma y se corte sola. Con auriculares no se usa",
            active=config.audio.cancelar_eco,
        )
        self.eco.connect(
            "notify::active", lambda f, _p: self._audio_cambia(cancelar_eco=f.get_active())
        )
        grupo.add(self.eco)

        prueba = Adw.ActionRow(
            title="Probar el micrófono", subtitle="Hablá: la barra tiene que moverse"
        )
        self.medidor = Gtk.LevelBar(
            min_value=0, max_value=1, valign=Gtk.Align.CENTER, hexpand=True, width_request=120
        )
        self._boton_prueba = Gtk.Button(label="Probar", valign=Gtk.Align.CENTER)
        self._boton_prueba.connect("clicked", lambda _b: self._probar_microfono())
        prueba.add_suffix(self.medidor)
        prueba.add_suffix(self._boton_prueba)
        grupo.add(prueba)

    def _probar_microfono(self) -> None:
        if self._prueba is not None:
            self._terminar_prueba()
            return
        elegido = self._config.audio.microfono
        dispositivo = AudioDevice(elegido, elegido, "", DeviceKind.MICROPHONE)
        self._prueba = MicrophoneStream(dispositivo)
        try:
            self._prueba.start(self._al_oir)
        except Exception as error:
            self._prueba = None
            self._boton_prueba.set_label("Probar")
            self.add_toast(Adw.Toast(title=f"No se pudo abrir el micrófono: {error}"))
            return
        self._boton_prueba.set_label("Parar")
        GLib.timeout_add(80, self._mostrar_nivel)
        GLib.timeout_add_seconds(SEGUNDOS_DE_PRUEBA, self._fin_de_la_prueba)

    def _al_oir(self, bloque) -> None:  # desde el hilo de captura
        import numpy as np

        # La captura ya entrega float32 entre -1 y 1 (lo que espera Silero).
        # Dividirlo otra vez por 32768 dejaba la barra siempre en cero.
        rms = float(np.sqrt(np.mean(np.square(bloque)))) if len(bloque) else 0.0
        # Escala a ojo: la voz normal cerca del micrófono ronda 0,05 de RMS.
        self._nivel = min(1.0, rms * 12)

    def _mostrar_nivel(self) -> bool:
        if self._prueba is None:
            self.medidor.set_value(0)
            return False
        self.medidor.set_value(self._nivel)
        return True

    def _fin_de_la_prueba(self) -> bool:
        self._terminar_prueba()
        return False

    def _terminar_prueba(self) -> None:
        if self._prueba is not None:
            self._prueba.stop()
            self._prueba = None
        if hasattr(self, "_boton_prueba"):
            self._boton_prueba.set_label("Probar")
            self.medidor.set_value(0)

    def _voz_cambia(self, **cambios: object) -> None:
        self._config = replace(self._config, voz=replace(self._config.voz, **cambios))  # type: ignore[arg-type]
        self._al_cambiar(self._config)

    def _dictado_cambia(self, **cambios: object) -> None:
        self._config = replace(self._config, dictado=replace(self._config.dictado, **cambios))  # type: ignore[arg-type]
        self._al_cambiar(self._config)

    def _audio_cambia(self, **cambios: object) -> None:
        self._config = replace(self._config, audio=replace(self._config.audio, **cambios))  # type: ignore[arg-type]
        self._al_cambiar(self._config)
