"""Las preferencias, en seis páginas (25/09/2026; antes eran «Voz» y «General»).

- **Voz**: cómo lee, por dónde habla y cómo escucha, y lo de llamarla por su
  nombre.
- **Cerebro**: el modelo local de Ollama y Claude con el plan del usuario.
- **Permisos**: la contraseña (cambiarla y cuántos intentos), internet y la
  terminal.
- **Cuentas**: Spotify, el atajo Super+C y la cuenta de Claude Code.
- **Memoria**: lo que recuerda, los recordatorios, las listas y la agenda.
- **General**: al cerrar, al iniciar la sesión, los avisos, el autoguardado,
  las actualizaciones y «Acerca de».

Cada cambio se aplica en el acto y se guarda en `config.toml`: no hay botón de
aceptar. Quien abre el diálogo le pasa `al_cambiar`, que recibe la
configuración nueva. **Lo que baja la guardia pide la contraseña**: comandos
que modifican sin contraseña, más intentos, y cambiar la contraseña misma.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from ce_ce import APP_ID, APP_TITULO, NOMBRE_ASISTENTE, VERSION  # noqa: E402
from ce_ce.core.audio.devices import AudioDevice, DeviceKind  # noqa: E402
from ce_ce.core.cerebro.claude import Uso  # noqa: E402
from ce_ce.core.config import MODELOS_DE_CLAUDE, Config  # noqa: E402
from ce_ce.core.despertar import PALABRA  # noqa: E402
from ce_ce.core.dictation.capture import MicrophoneStream  # noqa: E402
from ce_ce.core.dictation.modelos import MODELOS  # noqa: E402
from ce_ce.core.herramientas.mapas import Sitio  # noqa: E402
from ce_ce.core.herramientas.memoria import decir_cuando  # noqa: E402
from ce_ce.core.lectura.velocidad import (  # noqa: E402
    PASO_DE_VELOCIDAD,
    VELOCIDAD_MAXIMA,
    VELOCIDAD_MINIMA,
)
from ce_ce.core.memoria import Memoria  # noqa: E402
from ce_ce.core.seguridad import pin  # noqa: E402
from ce_ce.core.speech.voices import SPANISH_VOICES  # noqa: E402
from ce_ce.sysint import equipo  # noqa: E402
from ce_ce.ui import tema as temas  # noqa: E402
from ce_ce.ui.dictado import ControlDeDictado  # noqa: E402
from ce_ce.ui.voz import ControlDeVoz  # noqa: E402

# Cuánto dura la prueba del micrófono.
SEGUNDOS_DE_PRUEBA = 6
# Cada cuánto se revisa, con Preferencias abierta, si se conectó algo.
SEGUNDOS_ENTRE_REVISIONES = 2

_RESPALDOS = (
    ("callar", "Callar y seguir por escrito"),
    ("predeterminada", "Usar la predeterminada"),
)
# El modelo local que salió de comparar 28 (REGISTRO.md, 21/09/2026).
MODELO_RECOMENDADO = "qwen3:4b-instruct"


class PreferenciasDeVoz(Adw.PreferencesDialog):
    def __init__(
        self,
        config: Config,
        voz: ControlDeVoz,
        al_cambiar: Callable[[Config], None],
        dictado: ControlDeDictado | None = None,
        memoria: Memoria | None = None,
        verificar_pin: Callable[[str], bool] = lambda _escrito: False,
        uso_de_claude: Callable[[], Uso] | None = None,
        al_cambiar_autoguardado: Callable[[bool], None] | None = None,
        actualizar: Callable[[], None] | None = None,
    ) -> None:
        # Con seis páginas, buscar sirve.
        super().__init__(title="Preferencias", search_enabled=True)
        self._config = config
        self._al_cambiar = al_cambiar
        self._voz = voz
        self._dictado = dictado
        self._memoria = memoria
        self._verificar_pin = verificar_pin
        self._uso_de_claude = uso_de_claude
        self._al_cambiar_autoguardado = al_cambiar_autoguardado
        self._actualizar = actualizar
        # Verdadero mientras el código mueve un control: no es la persona.
        self._moviendo = False
        self._llenando = False
        self._salidas: list[str] = []
        self._microfonos: list[str] = []
        self._prueba: MicrophoneStream | None = None
        self._nivel = 0.0
        self._filas: list[tuple[Adw.PreferencesGroup, Gtk.Widget]] = []

        self._armar_voz()
        self._armar_cerebro()
        self._armar_permisos()
        self._armar_cuentas()
        self._armar_memoria()
        self._armar_general()

        # Mientras está abierta, lo que se conecte o desconecte aparece solo.
        self._reloj = GLib.timeout_add_seconds(SEGUNDOS_ENTRE_REVISIONES, self._revisar)
        self.connect("closed", lambda _d: self._al_cerrarse())

    def _pagina(self, titulo: str, icono: str) -> Adw.PreferencesPage:
        pagina = Adw.PreferencesPage(title=titulo, icon_name=icono)
        self.add(pagina)
        return pagina

    # --- Voz ------------------------------------------------------------------------

    def _armar_voz(self) -> None:
        config = self._config
        pagina = self._pagina("Voz", "audio-speakers-symbolic")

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
            description="Por dónde habla Cece. El resto de la computadora sigue con la suya.",
        )
        _ayuda(
            salida,
            "Los auriculares con cable de la notebook no son una salida aparte: comparten "
            "el «Audio Interno» con los parlantes, y al enchufarlos suena todo por ellos. "
            "Para que Cece hable por separado, usá auriculares Bluetooth o USB.",
        )
        pagina.add(salida)
        # Lo que hay ahora, no lo que había al abrir Ce.Ce.
        self._voz.refrescar()
        # El valor como subtítulo: a la derecha, los nombres largos se cortaban.
        self.salida = Adw.ComboRow(title="Salida", use_subtitle=True)
        self._llenar(self.salida, "salida")
        self.salida.connect("notify::selected", lambda f, _p: self._elegir(f, "salida"))
        salida.add(self.salida)

        self.respaldo = Adw.ComboRow(
            title="Si no está conectada",
            model=Gtk.StringList.new([texto for _, texto in _RESPALDOS]),
        )
        claves = [clave for clave, _ in _RESPALDOS]
        self.respaldo.set_selected(claves.index(config.audio.si_falta_la_salida))
        _valor_como_subtitulo(self.respaldo)
        self.respaldo.connect(
            "notify::selected",
            lambda f, _p: self._audio_cambia(si_falta_la_salida=claves[f.get_selected()]),
        )
        salida.add(self.respaldo)

        if self._dictado is not None:
            self._armar_microfono(pagina, self._dictado)
            self._armar_despertar(pagina)

    def _armar_microfono(self, pagina: Adw.PreferencesPage, dictado: ControlDeDictado) -> None:
        config = self._config
        grupo = Adw.PreferencesGroup(title="Micrófono", description="Por dónde te escucha Cece.")
        _ayuda(
            grupo,
            "El de unos auriculares con cable enchufados a la notebook no es un micrófono "
            "aparte: el sistema lo elige solo al enchufarlos («Audio Interno»). Uno "
            "Bluetooth o USB sí aparece aparte.",
        )
        pagina.add(grupo)
        self.microfono = Adw.ComboRow(title="Micrófono", use_subtitle=True)
        self._llenar(self.microfono, "microfono")
        self.microfono.connect("notify::selected", lambda f, _p: self._elegir(f, "microfono"))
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

        self.silencio = Adw.SpinRow.new_with_range(0.3, 3.0, 0.1)
        self.silencio.set_title("Silencio que cierra una frase")
        self.silencio.set_subtitle("En segundos. Más corto contesta antes, pero puede cortarte")
        self.silencio.set_digits(1)
        self.silencio.set_value(config.dictado.silencio_ms / 1000)
        self.silencio.connect(
            "notify::value",
            lambda f, _p: self._dictado_cambia(silencio_ms=round(f.get_value() * 1000)),
        )
        grupo.add(self.silencio)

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

    def _armar_despertar(self, pagina: Adw.PreferencesPage) -> None:
        config = self._config
        grupo = Adw.PreferencesGroup(
            title="Llamarla por su nombre",
            description=f"Con el micrófono abierto, «{PALABRA}» la despierta.",
        )
        pagina.add(grupo)
        self.continua = Adw.SwitchRow(
            title=f"Escuchar todo el tiempo y despertar al oír «{PALABRA}»",
            subtitle="También se la puede cortar hablándole encima",
            active=config.dictado.escucha_continua,
        )
        self.continua.connect(
            "notify::active", lambda f, _p: self._dictado_cambia(escucha_continua=f.get_active())
        )
        grupo.add(self.continua)

        self.espera = Adw.SpinRow.new_with_range(3, 30, 1)
        self.espera.set_title(f"Si sólo dicen «{PALABRA}», esperar el pedido")
        self.espera.set_subtitle("En segundos. Si no dicen nada, vuelve a dormirse")
        self.espera.set_value(config.dictado.espera_del_pedido)
        self.espera.connect(
            "notify::value",
            lambda f, _p: self._dictado_cambia(espera_del_pedido=int(f.get_value())),
        )
        grupo.add(self.espera)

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
            subtitle="Para que no se oiga a sí misma. Con auriculares no se usa",
            active=config.audio.cancelar_eco,
        )
        self.eco.connect(
            "notify::active", lambda f, _p: self._audio_cambia(cancelar_eco=f.get_active())
        )
        grupo.add(self.eco)
        for fila in (self.espera, self.con_bateria, self.eco):
            self.continua.bind_property("active", fila, "sensitive", 2)  # SYNC_CREATE

    # --- Salidas y micrófonos que van y vienen -----------------------------------

    def _opciones(self, cual: str) -> tuple[list[str], list[str]]:
        """Nombres y etiquetas de lo conectado ahora, más la elegida si no está.

        Los nodos de la cancelación de eco («ce-ce-…») no se ofrecen: son de
        Cece, no dispositivos para elegir.
        """
        if cual == "salida":
            conectados = [(s.nombre, s.etiqueta) for s in self._voz.salidas]
            nombres, etiquetas = [""], ["Predeterminada del sistema"]
            elegido, faltante = self._config.audio.salida, "desconectada"
        else:
            dictado = self._dictado
            conectados = (
                [(m.name, m.label) for m in dictado.microfonos()] if dictado is not None else []
            )
            nombres, etiquetas = [""], ["Micrófono predeterminado"]
            elegido, faltante = self._config.audio.microfono, "desconectado"
        for nombre, etiqueta in conectados:
            if not nombre.startswith("ce-ce-"):
                nombres.append(nombre)
                etiquetas.append(etiqueta)
        if elegido and elegido not in nombres:
            # La elegida no está conectada ahora: se muestra igual, para no perderla.
            nombres.append(elegido)
            etiquetas.append(f"{elegido} ({faltante})")
        return nombres, etiquetas

    def _llenar(self, fila: Adw.ComboRow, cual: str) -> bool:
        """Arma la lista; devuelve si cambió. No toca la configuración."""
        nombres, etiquetas = self._opciones(cual)
        modelo = fila.get_model()
        actuales = (
            [modelo.get_string(i) for i in range(modelo.get_n_items())]
            if isinstance(modelo, Gtk.StringList)
            else None
        )
        if actuales == etiquetas:
            return False
        elegido = self._config.audio.salida if cual == "salida" else self._config.audio.microfono
        self._llenando = True
        try:
            fila.set_model(Gtk.StringList.new(etiquetas))
            fila.set_selected(nombres.index(elegido))
        finally:
            self._llenando = False
        if cual == "salida":
            self._salidas = nombres
        else:
            self._microfonos = nombres
        return True

    def _elegir(self, fila: Adw.ComboRow, cual: str) -> None:
        if self._llenando:
            return
        nombres = self._salidas if cual == "salida" else self._microfonos
        indice = fila.get_selected()
        if 0 <= indice < len(nombres):
            self._audio_cambia(**{cual: nombres[indice]})

    def _revisar(self) -> bool:
        self._voz.refrescar()
        self._llenar(self.salida, "salida")
        if self._dictado is not None:
            self._llenar(self.microfono, "microfono")
        return True

    def _al_cerrarse(self) -> None:
        if self._reloj:
            GLib.source_remove(self._reloj)
            self._reloj = 0
        self._terminar_prueba()

    # --- Cerebro --------------------------------------------------------------------

    def _armar_cerebro(self) -> None:
        pagina = self._pagina("Cerebro", "emoji-objects-symbolic")
        local = Adw.PreferencesGroup(
            title="Modelo local",
            description="Piensa en esta computadora, con Ollama: nada sale de ella.",
        )
        pagina.add(local)
        self._modelos_locales = [self._config.cerebro.modelo]
        self.modelo_local = Adw.ComboRow(
            title="Modelo",
            model=Gtk.StringList.new(self._modelos_locales),
            use_subtitle=True,
        )
        self.modelo_local.connect("notify::selected", lambda f, _p: self._elegir_modelo_local(f))
        local.add(self.modelo_local)
        self.estado_de_ollama = Adw.ActionRow(title="Ollama", subtitle="Revisando…")
        local.add(self.estado_de_ollama)
        self._revisar_ollama()
        self._armar_claude(pagina)

    def _revisar_ollama(self) -> None:
        from ce_ce.core.cerebro.motor import MotorNoDisponible
        from ce_ce.core.cerebro.ollama import modelos_instalados

        direccion = self._config.cerebro.direccion

        def revisar() -> None:
            try:
                modelos, estado = modelos_instalados(direccion), ""
            except MotorNoDisponible as error:
                modelos, estado = [], str(error)
            GLib.idle_add(self._mostrar_modelos_locales, modelos, estado)

        threading.Thread(target=revisar, name="ollama", daemon=True).start()

    def _mostrar_modelos_locales(self, modelos: list[str], estado: str) -> bool:
        elegido = self._config.cerebro.modelo
        if elegido not in modelos:
            modelos = [*modelos, elegido]
        self._modelos_locales = modelos
        etiquetas = [f"{m} (el recomendado)" if m == MODELO_RECOMENDADO else m for m in modelos]
        self._llenando = True
        try:
            self.modelo_local.set_model(Gtk.StringList.new(etiquetas))
            self.modelo_local.set_selected(modelos.index(elegido))
        finally:
            self._llenando = False
        cantidad = len(modelos)
        self.estado_de_ollama.set_subtitle(
            estado or f"Andando, con {cantidad} modelo{'s' if cantidad != 1 else ''}"
        )
        return False

    def _elegir_modelo_local(self, fila: Adw.ComboRow) -> None:
        indice = fila.get_selected()
        if self._llenando or not 0 <= indice < len(self._modelos_locales):
            return
        modelo = self._modelos_locales[indice]
        if modelo != self._config.cerebro.modelo:
            self._seccion_cambia("cerebro", modelo=modelo)

    def _armar_claude(self, pagina: Adw.PreferencesPage) -> None:
        """Pensar con Claude, con el plan del usuario (core/cerebro/claude.py)."""
        grupo = Adw.PreferencesGroup(
            title="Claude",
            description=(
                "La charla viaja a Anthropic por Claude Code, con tu cuenta y tu plan Pro o "
                "Max. Si no está o se agota el plan, contesta el modelo local."
            ),
        )
        _ayuda(
            grupo,
            f"De fábrica, {NOMBRE_ASISTENTE} piensa con el modelo local y nada sale de la "
            "computadora. Con Claude gasta de los límites de tu plan, nunca crédito aparte: "
            "si Claude Code avisa que usaría crédito extra, se corta. Las acciones siguen "
            "pidiendo la contraseña, y Claude sólo tiene las herramientas de Cece.",
        )
        pagina.add(grupo)
        self.claude = Adw.SwitchRow(title="Pensar con Claude", active=self._config.claude.usar)
        self.claude.connect(
            "notify::active",
            lambda f, _p: self._seccion_cambia("claude", usar=f.get_active()),
        )
        grupo.add(self.claude)
        nombres = {"sonnet": "Sonnet (rápido)", "opus": "Opus (el más capaz, más lento)",
                   "haiku": "Haiku (el más liviano)"}  # fmt: skip
        self.modelo_claude = Adw.ComboRow(
            title="Modelo",
            model=Gtk.StringList.new([nombres[m] for m in MODELOS_DE_CLAUDE]),
            selected=MODELOS_DE_CLAUDE.index(self._config.claude.modelo),
        )
        _valor_como_subtitulo(self.modelo_claude)
        self.modelo_claude.connect(
            "notify::selected",
            lambda f, _p: self._seccion_cambia(
                "claude", modelo=MODELOS_DE_CLAUDE[f.get_selected()]
            ),
        )
        self.claude.bind_property("active", self.modelo_claude, "sensitive", 2)  # SYNC_CREATE
        grupo.add(self.modelo_claude)
        self.uso_claude = Adw.ActionRow(title="Uso del plan", subtitle="Todavía sin pedidos")
        self.nivel_claude = Gtk.LevelBar(
            min_value=0, max_value=1, valign=Gtk.Align.CENTER, width_request=120
        )
        self.uso_claude.add_suffix(self.nivel_claude)
        grupo.add(self.uso_claude)
        self._mostrar_uso()

    def _mostrar_uso(self) -> None:
        uso = self._uso_de_claude() if self._uso_de_claude is not None else Uso()
        if uso.decir():
            self.uso_claude.set_subtitle(f"Usado: {uso.decir()}")
            self.nivel_claude.set_value(uso.cinco_horas or 0.0)

    # --- Permisos -------------------------------------------------------------------

    def _armar_permisos(self) -> None:
        pagina = self._pagina("Permisos", "dialog-password-symbolic")

        clave = Adw.PreferencesGroup(
            title="Contraseña",
            description="La que piden las acciones que borran, cierran o cambian cosas.",
        )
        pagina.add(clave)
        cambiar = Adw.ActionRow(title="Cambiar la contraseña", subtitle="Pide la actual")
        boton = Gtk.Button(label="Cambiar", valign=Gtk.Align.CENTER)
        boton.connect("clicked", lambda _b: self._cambiar_contrasena())
        cambiar.add_suffix(boton)
        clave.add(cambiar)
        self.intentos = Adw.SpinRow.new_with_range(1, 5, 1)
        self.intentos.set_title("Intentos antes de cancelar")
        self.intentos.set_subtitle("Subirlos pide la contraseña")
        self.intentos.set_value(self._config.seguridad.intentos)
        self.intentos.connect("notify::value", lambda f, _p: self._cambiar_intentos(f))
        clave.add(self.intentos)

        red = Adw.PreferencesGroup(
            title="Internet",
            description=(
                "Clima, buscar en la web, el dólar, Wikipedia y leer páginas. Sólo viaja la "
                "consulta, nunca la charla; en la charla se marca con 🌐."
            ),
        )
        pagina.add(red)
        self.internet = Adw.SwitchRow(
            title="Dejar que Cece use internet", active=self._config.internet.permitir
        )
        self.internet.connect(
            "notify::active",
            lambda f, _p: self._seccion_cambia("internet", permitir=f.get_active()),
        )
        red.add(self.internet)

        comandos = Adw.PreferencesGroup(
            title="Terminal",
            description=(
                "Para lo que no tiene una función propia. Cada comando se muestra completo "
                "antes de correr, y nunca usa sudo."
            ),
        )
        pagina.add(comandos)
        self.terminal = Adw.SwitchRow(
            title="Dejar que Cece ejecute comandos", active=self._config.terminal.permitir
        )
        self.terminal.connect(
            "notify::active",
            lambda f, _p: self._seccion_cambia("terminal", permitir=f.get_active()),
        )
        comandos.add(self.terminal)
        self.lectura = Adw.SwitchRow(
            title="Los de sólo lectura, sin contraseña",
            subtitle="ls, df, uptime, git status…",
            active=self._config.terminal.lectura_sin_contrasena,
        )
        self.lectura.connect(
            "notify::active",
            lambda f, _p: self._seccion_cambia("terminal", lectura_sin_contrasena=f.get_active()),
        )
        self.terminal.bind_property("active", self.lectura, "sensitive", 2)  # SYNC_CREATE
        comandos.add(self.lectura)
        self.modificacion = Adw.SwitchRow(
            title="Los que modifican, sin contraseña",
            subtitle=(
                "Borrar, instalar, cambiar archivos… Apagado, piden la contraseña. "
                "Para prenderlo hace falta la contraseña"
            ),
            active=self._config.terminal.modificacion_sin_contrasena,
        )
        self.modificacion.connect("notify::active", lambda f, _p: self._cambiar_modificacion(f))
        self.terminal.bind_property("active", self.modificacion, "sensitive", 2)
        comandos.add(self.modificacion)

    def _cambiar_modificacion(self, fila: Adw.SwitchRow) -> None:
        """Prenderlo apaga la regla de la clave escrita: se pide la contraseña.

        Apagarlo no la pide: volver a lo seguro no tiene riesgo.
        """
        if self._moviendo:
            return
        if not fila.get_active():
            self._seccion_cambia("terminal", modificacion_sin_contrasena=False)
            return
        # Queda apagado hasta que la contraseña sea correcta.
        self._mover(fila, False)

        def prender() -> None:
            self._mover(fila, True)
            self._seccion_cambia("terminal", modificacion_sin_contrasena=True)

        self._con_contrasena(
            "¿Comandos que modifican, sin contraseña?",
            f"{NOMBRE_ASISTENTE} va a poder borrar, instalar o cambiar cosas por la "
            "terminal sin preguntarte. Escribí la contraseña para confirmarlo.",
            "Prender",
            prender,
        )

    def _cambiar_intentos(self, fila: Adw.SpinRow) -> None:
        """Bajarlos es más seguro y no pide nada; subirlos pide la contraseña."""
        if self._moviendo:
            return
        nuevos, actuales = int(fila.get_value()), self._config.seguridad.intentos
        if nuevos <= actuales:
            self._seccion_cambia("seguridad", intentos=nuevos)
            return
        self._mover_valor(fila, actuales)

        def subir() -> None:
            self._mover_valor(fila, nuevos)
            self._seccion_cambia("seguridad", intentos=nuevos)

        self._con_contrasena(
            f"¿{nuevos} intentos para la contraseña?",
            "Con más intentos, adivinarla es más fácil. Escribí la contraseña para confirmarlo.",
            "Subir",
            subir,
        )

    def _con_contrasena(
        self, pregunta: str, explicacion: str, verbo: str, hacer: Callable[[], None]
    ) -> None:
        """Lo que baja la guardia se confirma escribiendo la contraseña."""
        clave = Gtk.PasswordEntry(show_peek_icon=True, placeholder_text="Contraseña")
        dialogo = Adw.AlertDialog(heading=pregunta, body=explicacion, extra_child=clave)
        dialogo.add_response("no", "Cancelar")
        dialogo.add_response("si", verbo)
        dialogo.set_response_appearance("si", Adw.ResponseAppearance.DESTRUCTIVE)
        dialogo.set_default_response("no")
        dialogo.set_close_response("no")

        def al_responder(_d: Adw.AlertDialog, respuesta: str) -> None:
            escrito = clave.get_text()
            clave.set_text("")
            if respuesta != "si":
                return

            # Un instante después de «response», como todos los diálogos de Ce.Ce.
            def decidir() -> bool:
                if self._verificar_pin(escrito):
                    hacer()
                else:
                    self.add_toast(Adw.Toast(title="Contraseña incorrecta: no se cambió nada."))
                return False

            GLib.idle_add(decidir)

        dialogo.connect("response", al_responder)
        dialogo.present(self)

    def _cambiar_contrasena(self) -> None:
        """La actual, la nueva y otra vez la nueva, como `ce-ce --cambiar-pin`."""
        # Con un hash roto no hay actual que verificar (config.py lo deja así
        # a propósito: bloquea lo destructivo hasta que se arregle).
        pide_actual = pin.es_hash_valido(self._config.seguridad.pin_hash)
        caja = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        actual = Gtk.PasswordEntry(show_peek_icon=True, placeholder_text="Contraseña actual")
        nueva = Gtk.PasswordEntry(
            show_peek_icon=True,
            placeholder_text=f"Nueva ({pin.LARGO_MINIMO} a {pin.LARGO_MAXIMO} números)",
        )
        repetida = Gtk.PasswordEntry(show_peek_icon=True, placeholder_text="Repetí la nueva")
        for entrada in (actual, nueva, repetida) if pide_actual else (nueva, repetida):
            caja.append(entrada)
        dialogo = Adw.AlertDialog(
            heading="Cambiar la contraseña",
            body="Sólo números. La vas a escribir cada vez que Cece vaya a hacer algo delicado.",
            extra_child=caja,
        )
        # Para las pruebas de la ventana, que la escriben.
        dialogo.entradas = (actual, nueva, repetida)
        dialogo.add_response("no", "Cancelar")
        dialogo.add_response("si", "Cambiar")
        dialogo.set_response_appearance("si", Adw.ResponseAppearance.SUGGESTED)
        dialogo.set_default_response("si")
        dialogo.set_close_response("no")

        def al_responder(_d: Adw.AlertDialog, respuesta: str) -> None:
            escritas = [e.get_text() for e in (actual, nueva, repetida)]
            for entrada in (actual, nueva, repetida):
                entrada.set_text("")
            if respuesta != "si":
                return

            def decidir() -> bool:
                self._guardar_contrasena(pide_actual, *escritas)
                return False

            GLib.idle_add(decidir)

        dialogo.connect("response", al_responder)
        dialogo.present(self)

    def _guardar_contrasena(
        self, pide_actual: bool, actual: str, nueva: str, repetida: str
    ) -> None:
        if pide_actual and not self._verificar_pin(actual):
            aviso = "La contraseña actual no es esa: no se cambió."
        elif not pin.es_pin_valido(nueva):
            aviso = f"Tiene que ser de {pin.LARGO_MINIMO} a {pin.LARGO_MAXIMO} números."
        elif nueva != repetida:
            aviso = "Las dos nuevas no coinciden: no se cambió."
        else:
            self._seccion_cambia("seguridad", pin_hash=pin.hashear(nueva))
            aviso = "Listo: la contraseña nueva ya vale."
        self.add_toast(Adw.Toast(title=aviso))

    # --- Cuentas --------------------------------------------------------------------

    def _armar_cuentas(self) -> None:
        pagina = self._pagina("Cuentas", "system-users-symbolic")
        self._armar_spotify(pagina)
        self._armar_onedrive(pagina)
        self._armar_google_drive(pagina)

        atajo = Adw.PreferencesGroup(title="Atajo de teclado")
        pagina.add(atajo)
        from ce_ce.sysint import atajo_gnome

        self.atajo = Adw.SwitchRow(
            title="Super+C para hablarle desde cualquier lado",
            subtitle="Un atajo de GNOME: abre Cece y la deja escuchando",
            active=atajo_gnome.instalado(),
        )
        self.atajo.connect("notify::active", lambda f, _p: self._cambiar_atajo(f))
        atajo.add(self.atajo)

        claude = Adw.PreferencesGroup(
            title="Claude Code",
            description="La cuenta con la que Cece piensa con Claude (Cerebro).",
        )
        _ayuda(
            claude,
            "Cece no guarda ninguna cuenta: usa la que tenga iniciada Claude Code en esta "
            "computadora. Para cambiarla, en una terminal: claude auth logout y después "
            "claude auth login.",
        )
        pagina.add(claude)
        self.cuenta_claude = Adw.ActionRow(title="Cuenta", subtitle="Revisando Claude Code…")
        claude.add(self.cuenta_claude)
        self._revisar_claude()

    def _armar_onedrive(self, pagina: Adw.PreferencesPage) -> None:
        """Por GNOME (Cuentas en línea) o con una app propia (sysint/onedrive.py)."""
        grupo = Adw.PreferencesGroup(
            title="OneDrive",
            description=(
                "Para buscar, bajar, subir, compartir y borrar archivos. Compartir y "
                "borrar piden la contraseña."
            ),
        )
        ayuda = _ayuda(
            None,
            "Dos formas, la que prefieras. Por GNOME: Configuración → Cuentas en línea → "
            "Microsoft 365, con «Archivos» prendido; no hay nada que registrar. Con tu "
            "app: registrala en entra.microsoft.com como aplicación cliente pública "
            "(escritorio), con dirección de vuelta http://localhost, cuentas personales "
            "y de trabajo, y los permisos Files.ReadWrite.All, offline_access y "
            "User.Read; pegá su Client ID y conectá. Si están las dos, se usa tu app.",
        )
        gnome = Gtk.Button(label="Cuentas en línea", valign=Gtk.Align.CENTER)
        gnome.connect("clicked", lambda _b: self._abrir_cuentas_en_linea())
        cabecera = Gtk.Box(spacing=6)
        cabecera.append(ayuda)
        cabecera.append(gnome)
        grupo.set_header_suffix(cabecera)
        pagina.add(grupo)
        self.onedrive_estado = Adw.ActionRow(title="Cuenta", subtitle="Revisando…")
        grupo.add(self.onedrive_estado)
        self.onedrive_id = Adw.EntryRow(
            title="Client ID de tu app (opcional)", show_apply_button=True
        )
        self.onedrive_id.set_text(self._config.onedrive.client_id)
        self.onedrive_id.connect(
            "apply", lambda f: self._seccion_cambia("onedrive", client_id=f.get_text().strip())
        )
        grupo.add(self.onedrive_id)
        self.onedrive_propia = Adw.ActionRow(title="Con tu app")
        self._boton_onedrive = Gtk.Button(valign=Gtk.Align.CENTER)
        self._boton_onedrive.connect("clicked", lambda _b: self._alternar_onedrive())
        self.onedrive_propia.add_suffix(self._boton_onedrive)
        grupo.add(self.onedrive_propia)
        self._mostrar_onedrive()

    def _armar_google_drive(self, pagina: Adw.PreferencesPage) -> None:
        """Con un proyecto propio en Google Cloud (sysint/google_drive.py)."""
        grupo = Adw.PreferencesGroup(
            title="Google (Drive, Calendar, Tareas y Gmail)",
            description=(
                "Una sola conexión para las tres. Hace falta un proyecto propio en Google "
                "Cloud; si falta algún permiso, lo dice abajo."
            ),
        )
        ayuda = _ayuda(
            None,
            "Una sola vez, en console.cloud.google.com: creá un proyecto y prendé la "
            "«Google Drive API», la «Google Calendar API» y la «Google Tasks API». En la "
            "pantalla de consentimiento (usuarios externos, «En prueba»), sumá tu cuenta "
            "como usuario de prueba. En «Clientes», creá uno de tipo «App de escritorio» "
            "y pegá acá su Client ID y su secreto. Al autorizar, Google avisa que la app "
            "no está verificada: «Avanzado» → «Ir a Cece». Si prendés una API después, "
            "tocá Reconectar para darle el permiso.",
        )
        consola = Gtk.Button(label="Abrir la consola", valign=Gtk.Align.CENTER)
        consola.connect(
            "clicked", lambda _b: equipo.abrir("https://console.cloud.google.com/auth/clients")
        )
        cabecera = Gtk.Box(spacing=6)
        cabecera.append(ayuda)
        cabecera.append(consola)
        grupo.set_header_suffix(cabecera)
        pagina.add(grupo)
        self.drive_id = Adw.EntryRow(title="Client ID", show_apply_button=True)
        self.drive_id.set_text(self._config.google_drive.client_id)
        self.drive_id.connect(
            "apply", lambda f: self._seccion_cambia("google_drive", client_id=f.get_text().strip())
        )
        grupo.add(self.drive_id)
        # El secreto no se guarda en config.toml: sólo al conectar, con el acceso.
        self.drive_secreto = Adw.PasswordEntryRow(title="Client Secret")
        grupo.add(self.drive_secreto)
        self.drive_estado = Adw.ActionRow(title="Cuenta")
        # En prueba, el acceso vence cada 7 días: reconectar reusa lo guardado.
        self._boton_reconectar = Gtk.Button(label="Reconectar", valign=Gtk.Align.CENTER)
        self._boton_reconectar.connect("clicked", lambda _b: self._conectar_google_drive(None))
        self.drive_estado.add_suffix(self._boton_reconectar)
        self._boton_drive = Gtk.Button(valign=Gtk.Align.CENTER)
        self._boton_drive.connect("clicked", lambda _b: self._alternar_google_drive())
        self.drive_estado.add_suffix(self._boton_drive)
        grupo.add(self.drive_estado)
        self.drive_en_prueba = Adw.SwitchRow(
            title="Proyecto «En prueba»",
            subtitle="Google vence el acceso cada 7 días: Cece avisa un día antes",
            active=self._config.google_drive.en_prueba,
        )
        self.drive_en_prueba.connect(
            "notify::active",
            lambda f, _p: self._seccion_cambia("google_drive", en_prueba=f.get_active()),
        )
        grupo.add(self.drive_en_prueba)
        self._mostrar_google_drive()

    def _mostrar_google_drive(self, detalle: str = "") -> None:
        from ce_ce.sysint.google_drive import GoogleDrive

        drive = GoogleDrive()
        conectada = drive.conectada()
        self.drive_estado.set_subtitle(detalle or drive.estado())
        self._boton_drive.set_label("Desconectar" if conectada else "Conectar")
        self._boton_drive.set_sensitive(True)
        # Sólo cuando sirve (pedido del usuario, 28/09/2026): falta un permiso,
        # Google la rechazó, o vence en menos de un día.
        self._boton_reconectar.set_visible(
            conectada and drive.cuenta.necesita_reconectar(self._config.google_drive.en_prueba)
        )
        self._boton_reconectar.set_sensitive(True)
        self.drive_secreto.set_visible(not conectada)

    def _alternar_google_drive(self) -> None:
        from ce_ce.sysint.google_drive import GoogleDrive

        drive = GoogleDrive()
        if drive.conectada():
            drive.desconectar()
            self._mostrar_google_drive()
            return
        client_id = self.drive_id.get_text().strip()
        secreto = self.drive_secreto.get_text().strip()
        if not client_id or not secreto:
            self.add_toast(Adw.Toast(title="Primero pegá el Client ID y el secreto de tu app."))
            return
        self._seccion_cambia("google_drive", client_id=client_id)
        self._conectar_google_drive((client_id, secreto))

    def _conectar_google_drive(self, datos: tuple[str, str] | None) -> None:
        """Con `datos` (Client ID y secreto) la primera vez; sin, reconecta con
        lo guardado."""
        from ce_ce.core.herramientas.nube import SinNube
        from ce_ce.sysint.google_drive import GoogleDrive

        drive = GoogleDrive()
        self._boton_drive.set_sensitive(False)
        self._boton_reconectar.set_sensitive(False)
        self.drive_estado.set_subtitle("Esperando que autorices en el navegador…")

        def conectar() -> None:
            try:
                cuenta = (
                    drive.conectar(datos[0], datos[1], equipo.abrir)
                    if datos is not None
                    else drive.reconectar(equipo.abrir)
                )
                resultado = f"Conectada: {cuenta}"
            except SinNube as error:
                resultado = str(error)
            except OSError as error:
                resultado = f"No se pudo esperar la respuesta de Google: {error}"

            def mostrar() -> bool:
                self.drive_secreto.set_text("")
                self._mostrar_google_drive(resultado)
                return False

            GLib.idle_add(mostrar)

        threading.Thread(target=conectar, name="google-drive", daemon=True).start()

    def _abrir_cuentas_en_linea(self) -> None:
        from ce_ce.sysint.onedrive import abrir_cuentas_en_linea

        try:
            abrir_cuentas_en_linea()
        except OSError as error:
            self.add_toast(Adw.Toast(title=f"No pude abrir Cuentas en línea: {error}"))

    def _mostrar_onedrive(self, detalle: str = "") -> None:
        from ce_ce.sysint.onedrive import OneDrive

        onedrive = OneDrive()

        def revisar() -> None:
            estado, propia = onedrive.estado(), onedrive.fuente() == "propia"

            def mostrar() -> bool:
                self.onedrive_estado.set_subtitle(detalle or estado)
                self._boton_onedrive.set_label("Desconectar" if propia else "Conectar")
                self._boton_onedrive.set_sensitive(True)
                self.onedrive_propia.set_subtitle(
                    "Conectada" if propia else "Para usar tu app en vez de la de GNOME"
                )
                return False

            GLib.idle_add(mostrar)

        threading.Thread(target=revisar, name="onedrive", daemon=True).start()

    def _alternar_onedrive(self) -> None:
        from ce_ce.core.herramientas.nube import SinNube
        from ce_ce.sysint.onedrive import OneDrive

        onedrive = OneDrive()
        if onedrive.fuente() == "propia":
            onedrive.desconectar()
            self._mostrar_onedrive()
            return
        client_id = self.onedrive_id.get_text().strip()
        if not client_id:
            self.add_toast(Adw.Toast(title="Primero pegá el Client ID de tu app de Microsoft."))
            return
        self._seccion_cambia("onedrive", client_id=client_id)
        self._boton_onedrive.set_sensitive(False)
        self.onedrive_estado.set_subtitle("Esperando que autorices en el navegador…")

        def conectar() -> None:
            try:
                resultado = f"Conectada con tu app: {onedrive.conectar(client_id, equipo.abrir)}"
            except SinNube as error:
                resultado = str(error)
            except OSError as error:
                resultado = f"No se pudo esperar la respuesta de Microsoft: {error}"

            def mostrar() -> bool:
                self._mostrar_onedrive(resultado)
                return False

            GLib.idle_add(mostrar)

        threading.Thread(target=conectar, name="onedrive", daemon=True).start()

    def _cambiar_atajo(self, fila: Adw.SwitchRow) -> None:
        from ce_ce.sysint import atajo_gnome
        from ce_ce.sysint.comando import este_comando

        if self._moviendo:
            return
        try:
            if fila.get_active():
                otro = atajo_gnome.ocupada_por()
                if otro:
                    self._mover(fila, False)
                    self.add_toast(Adw.Toast(title=f"Super+C ya lo usa «{otro}»: no lo piso."))
                    return
                atajo_gnome.instalar(f"{este_comando()} --dictar")
            else:
                atajo_gnome.quitar()
        except atajo_gnome.SinAtajosDeGnome as error:
            self._mover(fila, not fila.get_active())
            self.add_toast(Adw.Toast(title=str(error)))

    def _revisar_claude(self) -> None:
        from ce_ce.core.cerebro.claude import revisar_cuenta

        def revisar() -> None:
            cuenta = revisar_cuenta()
            plan = f"Plan {cuenta.plan.capitalize()}, con Claude Code"
            texto = plan if cuenta.lista else cuenta.motivo

            def mostrar() -> bool:
                self.cuenta_claude.set_subtitle(texto)
                return False

            GLib.idle_add(mostrar)

        threading.Thread(target=revisar, name="claude", daemon=True).start()

    def _armar_spotify(self, pagina: Adw.PreferencesPage) -> None:
        """Conectar la cuenta, para darle play a una playlist por su nombre."""
        from ce_ce.sysint import spotify

        grupo = Adw.PreferencesGroup(
            title="Spotify",
            description="Para que Cece ponga una playlist, canción o artista por su nombre.",
        )
        pagina.add(grupo)
        ayuda = _ayuda(
            None,
            "Una sola vez: en developer.spotify.com creá una app (Web API) con la dirección "
            f"de redirección {spotify.REDIRECCION}, pegá acá su Client ID y conectá. Sirve "
            "con cuentas gratuitas y Premium.",
        )
        panel = Gtk.Button(label="Abrir el panel", valign=Gtk.Align.CENTER)
        panel.connect("clicked", lambda _b: equipo.abrir("https://developer.spotify.com/dashboard"))
        cabecera = Gtk.Box(spacing=6)
        cabecera.append(ayuda)
        cabecera.append(panel)
        grupo.set_header_suffix(cabecera)
        self.spotify_id = Adw.EntryRow(title="Client ID", show_apply_button=True)
        self.spotify_id.set_text(self._config.spotify.client_id)
        self.spotify_id.connect(
            "apply",
            lambda f: self._seccion_cambia("spotify", client_id=f.get_text().strip()),
        )
        grupo.add(self.spotify_id)
        self.spotify_estado = Adw.ActionRow(title="Cuenta")
        self._boton_spotify = Gtk.Button(valign=Gtk.Align.CENTER)
        self._boton_spotify.connect("clicked", lambda _b: self._alternar_spotify())
        self.spotify_estado.add_suffix(self._boton_spotify)
        grupo.add(self.spotify_estado)
        self._mostrar_spotify()

    def _mostrar_spotify(self, detalle: str = "") -> None:
        from ce_ce.sysint import spotify

        conectada = spotify.conectada()
        self.spotify_estado.set_subtitle(
            detalle or ("Conectada" if conectada else "Sin conectar: abre la búsqueda y elegís vos")
        )
        self._boton_spotify.set_label("Desconectar" if conectada else "Conectar")
        self._boton_spotify.set_sensitive(True)

    def _alternar_spotify(self) -> None:
        from ce_ce.sysint import spotify

        if spotify.conectada():
            spotify.desconectar()
            self._mostrar_spotify()
            return
        client_id = self.spotify_id.get_text().strip()
        if not client_id:
            self.add_toast(Adw.Toast(title="Primero pegá el Client ID de tu app de Spotify."))
            return
        self._seccion_cambia("spotify", client_id=client_id)
        self._boton_spotify.set_sensitive(False)
        self.spotify_estado.set_subtitle("Esperando que autorices en el navegador…")

        def conectar() -> None:
            try:
                cuenta = spotify.iniciar_sesion(client_id, equipo.abrir)
                resultado = f"Conectada: {cuenta}"
            except spotify.SinSpotify as error:
                resultado = str(error)
            except OSError as error:  # el puerto ocupado, por ejemplo
                resultado = f"No se pudo esperar la respuesta de Spotify: {error}"

            def mostrar() -> bool:
                self._mostrar_spotify(resultado)
                return False

            GLib.idle_add(mostrar)

        threading.Thread(target=conectar, name="spotify", daemon=True).start()

    # --- Memoria --------------------------------------------------------------------

    def _armar_memoria(self) -> None:
        pagina = self._pagina("Memoria", "user-bookmarks-symbolic")
        self.grupo_recuerdos = Adw.PreferencesGroup(
            title=f"Lo que {NOMBRE_ASISTENTE} recuerda",
            description="En todas las charlas. Pedíselo diciendo «acordate de que…».",
        )
        pagina.add(self.grupo_recuerdos)
        self.grupo_recordatorios = Adw.PreferencesGroup(title="Recordatorios pendientes")
        pagina.add(self.grupo_recordatorios)
        self.grupo_listas = Adw.PreferencesGroup(
            title="Listas", description="«Agregá leche a la lista del súper»."
        )
        pagina.add(self.grupo_listas)
        self.grupo_contactos = Adw.PreferencesGroup(
            title="Agenda",
            description="Para mandar un WhatsApp o un mail por el nombre.",
        )
        agregar = Gtk.Button(
            icon_name="list-add-symbolic",
            valign=Gtk.Align.CENTER,
            tooltip_text="Agregar un contacto",
            css_classes=["flat"],
        )
        agregar.connect("clicked", lambda _b: self._agregar_contacto())
        self.grupo_contactos.set_header_suffix(agregar)
        pagina.add(self.grupo_contactos)
        # Mapas (29/09/2026): desde dónde calcular «¿cómo llego…?».
        self.grupo_lugares = Adw.PreferencesGroup(
            title="Lugares",
            description=(
                "Para «¿cómo llego…?» y «desde el trabajo». La estrella marca el "
                "predeterminado: desde donde se calcula si no decís otro."
            ),
        )
        agregar_lugar = Gtk.Button(
            icon_name="list-add-symbolic",
            valign=Gtk.Align.CENTER,
            tooltip_text="Agregar un lugar",
            css_classes=["flat"],
        )
        agregar_lugar.connect("clicked", lambda _b: self._agregar_lugar())
        self.grupo_lugares.set_header_suffix(agregar_lugar)
        pagina.add(self.grupo_lugares)
        self.mostrar_memoria()

    def mostrar_memoria(self) -> None:
        """Rearma las cuatro listas desde la memoria (al abrir y después de cambiar)."""
        for grupo, fila in self._filas:
            grupo.remove(fila)
        self._filas = []
        memoria = self._memoria
        if memoria is None:
            return
        for recuerdo in memoria.recuerdos():
            self._fila(
                self.grupo_recuerdos,
                recuerdo.texto,
                "",
                f"¿Olvidar «{recuerdo.texto}»?",
                "Olvidar",
                _con(memoria.olvidar, recuerdo.numero),
            )
        if not memoria.recuerdos():
            self._fila(self.grupo_recuerdos, "Todavía no le pediste que recuerde nada.")
        ahora = datetime.now()
        for recordatorio in memoria.pendientes():
            cuando = decir_cuando(recordatorio.cuando, ahora)
            self._fila(
                self.grupo_recordatorios,
                recordatorio.texto,
                cuando.capitalize(),
                f"¿Cancelar el recordatorio «{recordatorio.texto}» de {cuando}?",
                "Cancelar el recordatorio",
                _con(memoria.cancelar, recordatorio.numero),
            )
        if not memoria.pendientes():
            self._fila(self.grupo_recordatorios, "No hay recordatorios pendientes.")
        self._mostrar_listas(memoria)
        for contacto in memoria.contactos():
            datos = " · ".join(d for d in (_telefono(contacto.telefono), contacto.mail) if d)
            self._fila(
                self.grupo_contactos,
                contacto.nombre,
                datos,
                f"¿Borrar a {contacto.nombre} de la agenda?",
                "Borrar",
                _con(memoria.borrar_contacto, contacto.numero),
            )
        if not memoria.contactos():
            self._fila(self.grupo_contactos, "La agenda está vacía.", "Agregá uno con el +")
        self._mostrar_lugares(memoria)

    def _mostrar_lugares(self, memoria: Memoria) -> None:
        for lugar in memoria.lugares():
            fila = Adw.ActionRow(
                title=GLib.markup_escape_text(lugar.nombre),
                subtitle=GLib.markup_escape_text(lugar.direccion),
            )
            estrella = Gtk.Button(
                icon_name="starred-symbolic" if lugar.predeterminado else "non-starred-symbolic",
                valign=Gtk.Align.CENTER,
                tooltip_text=(
                    "Es el predeterminado" if lugar.predeterminado else "Usar como predeterminado"
                ),
                css_classes=["flat"],
            )
            estrella.connect("clicked", lambda _b, n=lugar.numero: self._predeterminar(memoria, n))
            fila.add_suffix(estrella)
            borrar = Gtk.Button(
                icon_name="user-trash-symbolic",
                valign=Gtk.Align.CENTER,
                tooltip_text="Borrar",
                css_classes=["flat"],
            )
            borrar.connect(
                "clicked",
                lambda _b, g=lugar: self._confirmar(
                    f"¿Borrar el lugar «{g.nombre}»?", "Borrar",
                    lambda: memoria.borrar_lugar(g.numero),
                ),
            )  # fmt: skip
            fila.add_suffix(borrar)
            self.grupo_lugares.add(fila)
            self._filas.append((self.grupo_lugares, fila))
        if not memoria.lugares():
            self._fila(self.grupo_lugares, "No hay lugares guardados.", "Agregá tu casa con el +")
        # Fase 2 del plan de mapas: cuánto habría ayudado Google (sólo en esta
        # máquina, sin nombres ni direcciones).
        from ce_ce.core.herramientas.mapas import resumen_de_uso

        uso = resumen_de_uso(memoria.uso_de_mapas(datetime.now() - timedelta(days=30)))
        self._fila(
            self.grupo_lugares,
            "Lo que les faltó a los mapas (30 días)",
            uso or "Todavía no hubo pedidos de mapas.",
        )

    def _predeterminar(self, memoria: Memoria, numero: int) -> None:
        memoria.predeterminar_lugar(numero)
        self.mostrar_memoria()

    def _agregar_lugar(self) -> None:
        """El nombre y la dirección; se busca la dirección (OpenStreetMap) y se
        muestra lo encontrado para confirmar antes de guardar."""
        if not self._config.internet.permitir:
            self.add_toast(Adw.Toast(
                title="Internet está apagado (Permisos): sin eso no se puede buscar la dirección."
            ))  # fmt: skip
            return
        caja = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        nombre = Gtk.Entry(placeholder_text="Nombre: casa, trabajo, facultad…")
        direccion = Gtk.Entry(placeholder_text="Dirección, con el número y la ciudad")
        caja.append(nombre)
        caja.append(direccion)
        dialogo = Adw.AlertDialog(heading="Agregar un lugar", extra_child=caja)
        dialogo.entradas = (nombre, direccion)
        dialogo.add_response("no", "Cancelar")
        dialogo.add_response("si", "Buscar")
        dialogo.set_response_appearance("si", Adw.ResponseAppearance.SUGGESTED)
        dialogo.set_default_response("si")
        dialogo.set_close_response("no")

        def al_responder(_d: Adw.AlertDialog, respuesta: str) -> None:
            quien, donde = nombre.get_text().strip(), direccion.get_text().strip()
            if respuesta != "si" or self._memoria is None:
                return
            if not quien or not donde:
                self._avisar_luego("Hacen falta el nombre y la dirección: no se guardó.")
                return
            if self._memoria.lugar(quien) is not None:
                self._avisar_luego(f"Ya hay un lugar «{quien}»: borralo antes.")
                return
            threading.Thread(
                target=self._buscar_lugar, args=(quien, donde), name="buscar-lugar", daemon=True
            ).start()

        dialogo.connect("response", al_responder)
        dialogo.present(self)

    def _avisar_luego(self, texto: str) -> None:
        """Un instante después de «response», como todo lo de los diálogos."""

        def avisar() -> bool:
            self.add_toast(Adw.Toast(title=texto))
            return False

        GLib.idle_add(avisar)

    def _buscar_lugar(self, nombre: str, direccion: str) -> None:
        """En un hilo aparte: la búsqueda sale a internet."""
        from ce_ce.core.herramientas.mapas import SinMapa
        from ce_ce.sysint.osm import OpenStreetMap

        memoria = self._memoria
        cerca = memoria.lugar_predeterminado() if memoria is not None else None
        try:
            encontrados = OpenStreetMap().buscar(
                direccion, (cerca.latitud, cerca.longitud) if cerca else None, limite=1
            )
            error = ""
        except SinMapa as falla:
            encontrados, error = [], str(falla)

        def mostrar() -> bool:
            if not encontrados:
                self.add_toast(Adw.Toast(
                    title=error or "No encontré esa dirección: probá con el número y la ciudad."
                ))  # fmt: skip
                return False
            self._confirmar_lugar(nombre, encontrados[0])
            return False

        GLib.idle_add(mostrar)

    def _confirmar_lugar(self, nombre: str, sitio: Sitio) -> None:
        dialogo = Adw.AlertDialog(
            heading=f"¿Guardar «{nombre}» acá?",
            body=f"{sitio.direccion}\n\nEs lo que encontré en OpenStreetMap.",
        )
        dialogo.add_response("no", "No es ésa")
        dialogo.add_response("si", "Guardar")
        dialogo.set_response_appearance("si", Adw.ResponseAppearance.SUGGESTED)
        dialogo.set_default_response("si")
        dialogo.set_close_response("no")

        def al_responder(_d: Adw.AlertDialog, respuesta: str) -> None:
            if respuesta != "si" or self._memoria is None:
                return
            memoria = self._memoria

            def guardar() -> bool:
                from ce_ce.core.memoria import SinMemoria

                try:
                    memoria.guardar_lugar(nombre, sitio.direccion, *sitio.punto)
                    aviso = f"Guardé «{nombre}»."
                except (SinMemoria, ValueError) as error:
                    aviso = f"No se guardó: {error}"
                self.add_toast(Adw.Toast(title=aviso))
                self.mostrar_memoria()
                return False

            GLib.idle_add(guardar)

        dialogo.connect("response", al_responder)
        dialogo.present(self)

    def _mostrar_listas(self, memoria: Memoria) -> None:
        listas = memoria.listas()
        for nombre, cantidad in listas.items():
            fila = Adw.ExpanderRow(
                title=GLib.markup_escape_text(nombre.capitalize()),
                subtitle=f"{cantidad} elemento{'s' if cantidad != 1 else ''}",
            )
            borrar = Gtk.Button(
                icon_name="user-trash-symbolic",
                valign=Gtk.Align.CENTER,
                tooltip_text="Borrar la lista",
                css_classes=["flat"],
            )
            borrar.connect(
                "clicked",
                lambda _b, n=nombre, c=cantidad: self._confirmar(
                    f"¿Borrar la lista «{n}», con {c} elemento{'s' if c != 1 else ''}?",
                    "Borrar",
                    lambda: memoria.borrar_lista(n),
                ),
            )
            fila.add_suffix(borrar)
            for elemento in memoria.lista(nombre):
                renglon = Adw.ActionRow(title=GLib.markup_escape_text(elemento))
                quitar = Gtk.Button(
                    icon_name="edit-delete-symbolic",
                    valign=Gtk.Align.CENTER,
                    tooltip_text="Quitar de la lista",
                    css_classes=["flat"],
                )
                # Quitar un elemento se deshace diciéndolo de nuevo: no pregunta.
                quitar.connect(
                    "clicked", lambda _b, n=nombre, e=elemento: self._quitar(memoria, n, e)
                )
                renglon.add_suffix(quitar)
                fila.add_row(renglon)
            self.grupo_listas.add(fila)
            self._filas.append((self.grupo_listas, fila))
        if not listas:
            self._fila(self.grupo_listas, "No hay listas.")

    def _quitar(self, memoria: Memoria, lista: str, elemento: str) -> None:
        memoria.quitar_de_lista(lista, elemento)
        self.mostrar_memoria()

    def _agregar_contacto(self) -> None:
        from ce_ce.core.herramientas.mensajes import normalizar_telefono
        from ce_ce.core.memoria import SinMemoria

        caja = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        nombre = Gtk.Entry(placeholder_text="Nombre")
        telefono = Gtk.Entry(placeholder_text="Celular, como lo decís: 11 2345 6789")
        telefono.set_input_purpose(Gtk.InputPurpose.PHONE)
        mail = Gtk.Entry(placeholder_text="Mail (opcional)")
        mail.set_input_purpose(Gtk.InputPurpose.EMAIL)
        for entrada in (nombre, telefono, mail):
            caja.append(entrada)
        dialogo = Adw.AlertDialog(heading="Agregar un contacto", extra_child=caja)
        dialogo.entradas = (nombre, telefono, mail)
        dialogo.add_response("no", "Cancelar")
        dialogo.add_response("si", "Guardar")
        dialogo.set_response_appearance("si", Adw.ResponseAppearance.SUGGESTED)
        dialogo.set_default_response("si")
        dialogo.set_close_response("no")

        def al_responder(_d: Adw.AlertDialog, respuesta: str) -> None:
            datos = tuple(e.get_text().strip() for e in (nombre, telefono, mail))
            if respuesta != "si" or self._memoria is None:
                return
            memoria = self._memoria

            def guardar() -> bool:
                quien, numero, correo = datos
                if not numero and not correo:
                    aviso = "Hace falta un celular o un mail: no se guardó."
                elif numero and len(normalizar_telefono(numero)) < 10:
                    aviso = "Ese celular parece incompleto: no se guardó."
                elif correo and "@" not in correo:
                    aviso = "Ese mail no parece un mail: no se guardó."
                else:
                    try:
                        guardado = memoria.guardar_contacto(
                            quien, normalizar_telefono(numero) if numero else "", correo
                        )
                        aviso = f"Guardé a {guardado.nombre} en la agenda."
                    except (SinMemoria, ValueError) as error:
                        aviso = f"No se guardó: {error}"
                self.add_toast(Adw.Toast(title=aviso))
                self.mostrar_memoria()
                return False

            GLib.idle_add(guardar)

        dialogo.connect("response", al_responder)
        dialogo.present(self)

    def _fila(
        self,
        grupo: Adw.PreferencesGroup,
        titulo: str,
        subtitulo: str = "",
        pregunta: str = "",
        verbo: str = "",
        borrar: Callable[[], object] | None = None,
    ) -> None:
        fila = Adw.ActionRow(title=GLib.markup_escape_text(titulo), subtitle=subtitulo)
        if borrar is not None:
            boton = Gtk.Button(
                icon_name="user-trash-symbolic",
                valign=Gtk.Align.CENTER,
                tooltip_text=verbo,
                css_classes=["flat"],
            )
            boton.connect("clicked", lambda _b: self._confirmar(pregunta, verbo, borrar))
            fila.add_suffix(boton)
        grupo.add(fila)
        self._filas.append((grupo, fila))

    def _confirmar(self, pregunta: str, verbo: str, borrar: Callable[[], object]) -> None:
        """Borrar a mano pregunta antes, como borrar una charla guardada."""
        dialogo = Adw.AlertDialog(heading=pregunta, body="No se puede deshacer.")
        dialogo.add_response("no", "No")
        dialogo.add_response("si", verbo)
        dialogo.set_response_appearance("si", Adw.ResponseAppearance.DESTRUCTIVE)
        dialogo.set_default_response("no")
        dialogo.set_close_response("no")

        def al_responder(_d: Adw.AlertDialog, respuesta: str) -> None:
            if respuesta != "si":
                return

            # Un instante después de «response», como todos los diálogos de
            # Ce.Ce (CLAUDE.md: con un clic real, «closed» llega antes).
            def hacer() -> bool:
                borrar()
                self.mostrar_memoria()
                return False

            GLib.idle_add(hacer)

        dialogo.connect("response", al_responder)
        dialogo.present(self)

    # --- General --------------------------------------------------------------------

    def _armar_general(self) -> None:
        pagina = self._pagina("General", "preferences-system-symbolic")

        apariencia = Adw.PreferencesGroup(
            title="Apariencia",
            description="Los colores de Cece: el escritorio no cambia. También en el menú ☰.",
        )
        pagina.add(apariencia)
        # A lo ancho, en su propia línea: al lado del título se cortaba el texto.
        self.tema = temas.selector(self._config.general.tema, con_texto=True)
        self.tema.set_homogeneous(True)
        self.tema.set_hexpand(True)
        self.tema.connect("notify::active-name", lambda g, _p: self._elegir_tema(g))
        apariencia.add(self.tema)

        cierre = Adw.PreferencesGroup(title="Al cerrar la ventana")
        pagina.add(cierre)
        self.seguir = Adw.SwitchRow(
            title="Seguir con la ventana cerrada",
            subtitle=(
                f"{NOMBRE_ASISTENTE} sigue escuchando y avisando los recordatorios. "
                "Para salir del todo: Ctrl+Q"
            ),
            active=self._config.general.seguir_al_cerrar,
        )
        self.seguir.connect(
            "notify::active",
            lambda f, _p: self._seccion_cambia("general", seguir_al_cerrar=f.get_active()),
        )
        cierre.add(self.seguir)
        self.al_iniciar = Adw.SwitchRow(
            title="Abrirla al iniciar la sesión",
            subtitle="Arranca sin ventana; se muestra abriendo Ce.Ce o con Super+C",
            active=self._config.general.arrancar_al_iniciar_sesion,
        )
        self.al_iniciar.connect(
            "notify::active",
            lambda f, _p: self._seccion_cambia(
                "general", arrancar_al_iniciar_sesion=f.get_active()
            ),
        )
        cierre.add(self.al_iniciar)

        avisos = Adw.PreferencesGroup(title="Avisos")
        pagina.add(avisos)
        self.bateria = Adw.SpinRow.new_with_range(0, 50, 5)
        self.bateria.set_title("Avisar con la batería baja")
        self.bateria.set_subtitle("Por debajo de este porcentaje. En 0 no avisa")
        self.bateria.set_value(self._config.avisos.bateria_baja)
        self.bateria.connect(
            "notify::value",
            lambda f, _p: self._seccion_cambia("avisos", bateria_baja=int(f.get_value())),
        )
        avisos.add(self.bateria)

        charlas = Adw.PreferencesGroup(title="Charlas")
        pagina.add(charlas)
        self.autoguardado = Adw.SwitchRow(
            title="Autoguardado",
            subtitle="Guardar sola la charla después de cada respuesta (también en el panel, F9)",
            active=self._config.charlas.autoguardado,
        )
        self.autoguardado.connect("notify::active", lambda f, _p: self._cambiar_autoguardado(f))
        charlas.add(self.autoguardado)

        version = Adw.PreferencesGroup(title="Versión")
        pagina.add(version)
        from ce_ce.sysint import instalacion

        instalada = instalacion.corriendo_la_instalada()
        self.version = Adw.ActionRow(
            title=f"{APP_TITULO} {VERSION}",
            subtitle=(
                "Instalada" if instalada else "Corriendo desde el repositorio: se actualiza con git"
            ),
        )
        self._boton_version = Gtk.Button(label="Buscar", valign=Gtk.Align.CENTER)
        self._boton_version.set_sensitive(instalada)
        self._boton_version.connect("clicked", lambda _b: self._buscar_version())
        self.version.add_suffix(self._boton_version)
        version.add(self.version)
        acerca = Adw.ActionRow(title=f"Acerca de {APP_TITULO}", activatable=True)
        acerca.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
        acerca.connect("activated", lambda _f: self._acerca_de())
        version.add(acerca)

    def _elegir_tema(self, grupo: Adw.ToggleGroup) -> None:
        if not self._moviendo:
            self._seccion_cambia("general", tema=grupo.get_active_name() or "sistema")

    def mostrar_tema(self, tema: str) -> None:
        """Lo cambiaron por otro lado (el menú, la voz): se muestra y se recuerda,
        así un cambio que se haga acá después no lo pisa."""
        self._config = replace(self._config, general=replace(self._config.general, tema=tema))
        self._moviendo = True
        try:
            self.tema.set_active_name(tema)
        finally:
            self._moviendo = False

    def _cambiar_autoguardado(self, fila: Adw.SwitchRow) -> None:
        self._config = replace(
            self._config, charlas=replace(self._config.charlas, autoguardado=fila.get_active())
        )
        if self._al_cambiar_autoguardado is not None:
            self._al_cambiar_autoguardado(fila.get_active())

    def _buscar_version(self) -> None:
        from ce_ce.sysint import instalacion

        if self._boton_version.get_label() == "Actualizar":
            if self._actualizar is not None:
                self._actualizar()
            self._boton_version.set_sensitive(False)
            self.version.set_subtitle("Actualizando… la versión nueva se usa al reiniciar")
            return
        self._boton_version.set_sensitive(False)
        self.version.set_subtitle("Buscando…")

        def buscar() -> None:
            try:
                novedad = instalacion.version_nueva()
            except Exception as error:  # git roto, sin repositorio…
                novedad, problema = None, f"No se pudo mirar: {error}"
            else:
                problema = ""

            def mostrar() -> bool:
                self._boton_version.set_sensitive(True)
                if novedad:
                    self.version.set_subtitle(f"Hay una versión nueva: {novedad}")
                    self._boton_version.set_label("Actualizar")
                else:
                    self.version.set_subtitle(problema or "Estás al día")
                return False

            GLib.idle_add(mostrar)

        threading.Thread(target=buscar, name="version", daemon=True).start()

    def _acerca_de(self) -> None:
        """El mismo «Acerca de» que el del menú (el de la aplicación)."""
        if not self.activate_action("app.acerca-de", None):
            Adw.AboutDialog(
                application_name=APP_TITULO, application_icon=APP_ID, version=VERSION
            ).present(self)

    # --- El micrófono de prueba ----------------------------------------------------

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

    # --- Guardar ----------------------------------------------------------------------

    def _mover(self, fila: Adw.SwitchRow, activo: bool) -> None:
        self._moviendo = True
        try:
            fila.set_active(activo)
        finally:
            self._moviendo = False

    def _mover_valor(self, fila: Adw.SpinRow, valor: float) -> None:
        self._moviendo = True
        try:
            fila.set_value(valor)
        finally:
            self._moviendo = False

    def _seccion_cambia(self, seccion: str, **cambios: object) -> None:
        nueva = replace(getattr(self._config, seccion), **cambios)
        self._config = replace(self._config, **{seccion: nueva})
        self._al_cambiar(self._config)

    def _voz_cambia(self, **cambios: object) -> None:
        self._seccion_cambia("voz", **cambios)

    def _dictado_cambia(self, **cambios: object) -> None:
        self._seccion_cambia("dictado", **cambios)

    def _audio_cambia(self, **cambios: object) -> None:
        self._seccion_cambia("audio", **cambios)


def _ayuda(grupo: Adw.PreferencesGroup | None, texto: str) -> Gtk.MenuButton:
    """Un «?» en la cabecera del grupo con la explicación larga, para que la
    descripción quede corta."""
    etiqueta = Gtk.Label(
        label=texto,
        wrap=True,
        max_width_chars=42,
        xalign=0,
        margin_top=6,
        margin_bottom=6,
        margin_start=6,
        margin_end=6,
    )
    boton = Gtk.MenuButton(
        icon_name="help-about-symbolic",
        valign=Gtk.Align.CENTER,
        tooltip_text="Más información",
        popover=Gtk.Popover(child=etiqueta),
        css_classes=["flat"],
    )
    if grupo is not None:
        grupo.set_header_suffix(boton)
    return boton


def _valor_como_subtitulo(fila: Adw.ComboRow) -> None:
    """El valor elegido como subtítulo: a la derecha, los largos se cortaban.

    Sólo se muestra si la lista llega con el subtítulo ya prendido: se le vuelve
    a poner. Llamarla antes de conectar «notify::selected», que cambia al medio.
    """
    elegida, modelo = fila.get_selected(), fila.get_model()
    fila.set_use_subtitle(True)
    fila.set_model(None)
    fila.set_model(modelo)
    fila.set_selected(elegida)


def _telefono(numero: str) -> str:
    """El celular guardado (5491123456789), como se lee: +54 9 11 2345-6789."""
    if len(numero) == 13 and numero.startswith("549"):
        return f"+54 9 {numero[3:5]} {numero[5:9]}-{numero[9:]}"
    return f"+{numero}" if numero else ""


def _con(borrar: Callable[[int], bool], numero: int) -> Callable[[], object]:
    """Fija el número ahora: una lambda en el bucle tomaría el del último."""
    return lambda: borrar(numero)
