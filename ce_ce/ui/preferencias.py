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
from gi.repository import Adw, Gtk  # noqa: E402

from ce_ce.core.config import Config  # noqa: E402
from ce_ce.core.lectura.velocidad import (  # noqa: E402
    PASO_DE_VELOCIDAD,
    VELOCIDAD_MAXIMA,
    VELOCIDAD_MINIMA,
)
from ce_ce.core.speech.voices import SPANISH_VOICES  # noqa: E402
from ce_ce.ui.voz import ControlDeVoz  # noqa: E402

_RESPALDOS = (
    ("callar", "Callar y seguir por escrito"),
    ("predeterminada", "Usar la predeterminada"),
)


class PreferenciasDeVoz(Adw.PreferencesDialog):
    def __init__(
        self, config: Config, voz: ControlDeVoz, al_cambiar: Callable[[Config], None]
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

    def _voz_cambia(self, **cambios: object) -> None:
        self._config = replace(self._config, voz=replace(self._config.voz, **cambios))  # type: ignore[arg-type]
        self._al_cambiar(self._config)

    def _audio_cambia(self, **cambios: object) -> None:
        self._config = replace(self._config, audio=replace(self._config.audio, **cambios))  # type: ignore[arg-type]
        self._al_cambiar(self._config)
