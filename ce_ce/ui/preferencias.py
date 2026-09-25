"""Las preferencias: la voz, el oído y, desde la Fase 6, lo general.

«Voz» dice si lee, con qué voz, a qué velocidad y por dónde, y cómo escucha.
«General» dice qué pasa al cerrar la ventana, los avisos, y muestra lo que Cece
recuerda y los recordatorios pendientes, para borrarlos a mano.

Cada cambio se aplica en el acto y se guarda en `config.toml`: no hay botón de
aceptar. Quien abre el diálogo le pasa `al_cambiar`, que recibe la
configuración nueva.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from ce_ce import NOMBRE_ASISTENTE  # noqa: E402
from ce_ce.core.audio.devices import AudioDevice, DeviceKind  # noqa: E402
from ce_ce.core.cerebro.claude import Uso  # noqa: E402
from ce_ce.core.config import MODELOS_DE_CLAUDE, Config  # noqa: E402
from ce_ce.core.despertar import PALABRA  # noqa: E402
from ce_ce.core.dictation.capture import MicrophoneStream  # noqa: E402
from ce_ce.core.dictation.modelos import MODELOS  # noqa: E402
from ce_ce.core.herramientas.memoria import decir_cuando  # noqa: E402
from ce_ce.core.lectura.velocidad import (  # noqa: E402
    PASO_DE_VELOCIDAD,
    VELOCIDAD_MAXIMA,
    VELOCIDAD_MINIMA,
)
from ce_ce.core.memoria import Memoria  # noqa: E402
from ce_ce.core.speech.voices import SPANISH_VOICES  # noqa: E402
from ce_ce.sysint import equipo  # noqa: E402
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
    ) -> None:
        super().__init__(title="Preferencias", search_enabled=False)
        self._config = config
        self._al_cambiar = al_cambiar
        self._voz = voz
        self._memoria = memoria
        self._verificar_pin = verificar_pin
        self._uso_de_claude = uso_de_claude
        # Verdadero mientras el código mueve un interruptor: no es la persona.
        self._moviendo = False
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
        # Lo que hay ahora, no lo que había al abrir Ce.Ce.
        voz.refrescar()
        self._llenando = False
        self._salidas: list[str] = []
        self._microfonos: list[str] = []
        self.salida = Adw.ComboRow(title="Salida")
        self._llenar(self.salida, "salida")
        self.salida.connect(
            "notify::selected",
            lambda f, _p: self._elegir(f, "salida"),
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
        self._dictado = dictado
        if dictado is not None:
            self._armar_microfono(pagina, config, dictado)
        # Mientras está abierta, lo que se conecte o desconecte aparece solo.
        self._reloj = GLib.timeout_add_seconds(SEGUNDOS_ENTRE_REVISIONES, self._revisar)
        self.connect("closed", lambda _d: self._al_cerrarse())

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
        self.microfono = Adw.ComboRow(title="Micrófono")
        self._llenar(self.microfono, "microfono")
        self.microfono.connect(
            "notify::selected",
            lambda f, _p: self._elegir(f, "microfono"),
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
        self._armar_general()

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

    # --- La página «General» (Fase 6) -------------------------------------------

    def _armar_general(self) -> None:
        pagina = Adw.PreferencesPage(title="General", icon_name="preferences-system-symbolic")
        self.add(pagina)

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
            "notify::active", lambda f, _p: self._general_cambia(seguir_al_cerrar=f.get_active())
        )
        cierre.add(self.seguir)
        self.al_iniciar = Adw.SwitchRow(
            title="Abrirla al iniciar la sesión",
            subtitle="Arranca sin ventana; se muestra abriendo Ce.Ce o con Super+C",
            active=self._config.general.arrancar_al_iniciar_sesion,
        )
        self.al_iniciar.connect(
            "notify::active",
            lambda f, _p: self._general_cambia(arrancar_al_iniciar_sesion=f.get_active()),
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
            lambda f, _p: self._avisos_cambia(bateria_baja=int(f.get_value())),
        )
        avisos.add(self.bateria)

        self._armar_claude(pagina)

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

        self._armar_spotify(pagina)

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

        self.grupo_recuerdos = Adw.PreferencesGroup(
            title=f"Lo que {NOMBRE_ASISTENTE} recuerda",
            description=(
                "Lo que le pediste que recuerde, en todas las charlas. Pedíselo "
                "diciendo «acordate de que…»."
            ),
        )
        pagina.add(self.grupo_recuerdos)
        self.grupo_recordatorios = Adw.PreferencesGroup(title="Recordatorios pendientes")
        pagina.add(self.grupo_recordatorios)
        self._filas: list[tuple[Adw.PreferencesGroup, Gtk.Widget]] = []
        self.mostrar_memoria()

    def mostrar_memoria(self) -> None:
        """Rearma las dos listas desde la memoria (al abrir y después de borrar)."""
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

    def _armar_claude(self, pagina: Adw.PreferencesPage) -> None:
        """Pensar con Claude, con el plan del usuario (core/cerebro/claude.py)."""
        grupo = Adw.PreferencesGroup(
            title="Cerebro",
            description=(
                f"De fábrica, {NOMBRE_ASISTENTE} piensa con el modelo local y nada sale de la "
                "computadora. Con Claude, la charla viaja a Anthropic por Claude Code, con tu "
                "cuenta: gasta de los límites de tu plan Pro o Max, nunca crédito aparte. Las "
                "acciones siguen pidiendo la contraseña. Si Claude no está o se agota el plan, "
                "contesta el modelo local."
            ),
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
        self.modelo_claude.connect(
            "notify::selected",
            lambda f, _p: self._seccion_cambia(
                "claude", modelo=MODELOS_DE_CLAUDE[f.get_selected()]
            ),
        )
        self.claude.bind_property("active", self.modelo_claude, "sensitive", 2)  # SYNC_CREATE
        grupo.add(self.modelo_claude)
        self.cuenta_claude = Adw.ActionRow(title="Cuenta", subtitle="Revisando Claude Code…")
        grupo.add(self.cuenta_claude)
        self._revisar_claude()

    def _revisar_claude(self) -> None:
        import threading

        from ce_ce.core.cerebro.claude import revisar_cuenta

        def revisar() -> None:
            cuenta = revisar_cuenta()
            if cuenta.lista:
                texto = f"Plan {cuenta.plan.capitalize()}, con Claude Code"
                uso = self._uso_de_claude() if self._uso_de_claude is not None else Uso()
                if uso.decir():
                    texto += f" · usado: {uso.decir()}"
            else:
                texto = cuenta.motivo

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
            description=(
                "Para que Cece ponga una playlist, canción o artista por su nombre. Una sola "
                "vez: en developer.spotify.com creá una app (Web API) con la dirección de "
                f"redirección {spotify.REDIRECCION}, pegá acá su Client ID y conectá."
            ),
        )
        pagina.add(grupo)
        panel = Gtk.Button(label="Abrir el panel", valign=Gtk.Align.CENTER)
        panel.connect("clicked", lambda _b: equipo.abrir("https://developer.spotify.com/dashboard"))
        grupo.set_header_suffix(panel)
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
        import threading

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
        clave = Gtk.PasswordEntry(show_peek_icon=True, placeholder_text="Contraseña")
        dialogo = Adw.AlertDialog(
            heading="¿Comandos que modifican, sin contraseña?",
            body=(
                f"{NOMBRE_ASISTENTE} va a poder borrar, instalar o cambiar cosas por la "
                "terminal sin preguntarte. Escribí la contraseña para confirmarlo."
            ),
            extra_child=clave,
        )
        dialogo.add_response("no", "Cancelar")
        dialogo.add_response("si", "Prender")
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
                    self._mover(fila, True)
                    self._seccion_cambia("terminal", modificacion_sin_contrasena=True)
                else:
                    self.add_toast(Adw.Toast(title="Contraseña incorrecta: sigue pidiéndola."))
                return False

            GLib.idle_add(decidir)

        dialogo.connect("response", al_responder)
        dialogo.present(self)

    def _mover(self, fila: Adw.SwitchRow, activo: bool) -> None:
        self._moviendo = True
        try:
            fila.set_active(activo)
        finally:
            self._moviendo = False

    def _seccion_cambia(self, seccion: str, **cambios: object) -> None:
        nueva = replace(getattr(self._config, seccion), **cambios)
        self._config = replace(self._config, **{seccion: nueva})
        self._al_cambiar(self._config)

    def _general_cambia(self, **cambios: object) -> None:
        self._config = replace(self._config, general=replace(self._config.general, **cambios))  # type: ignore[arg-type]
        self._al_cambiar(self._config)

    def _avisos_cambia(self, **cambios: object) -> None:
        self._config = replace(self._config, avisos=replace(self._config.avisos, **cambios))  # type: ignore[arg-type]
        self._al_cambiar(self._config)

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


def _con(borrar: Callable[[int], bool], numero: int) -> Callable[[], object]:
    """Fija el número ahora: una lambda en el bucle tomaría el del último."""
    return lambda: borrar(numero)
