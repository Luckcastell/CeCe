"""El arranque de la ventana: el único lugar donde se cruzan el core y GTK."""

from __future__ import annotations

import logging

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib  # noqa: E402

from ce_ce import APP_ID, APP_TITULO, NOMBRE_ASISTENTE, VERSION  # noqa: E402
from ce_ce.core import config as configuracion  # noqa: E402
from ce_ce.ui import estilo, tema  # noqa: E402
from ce_ce.ui.ventana import VentanaDeCharla  # noqa: E402

log = logging.getLogger(__name__)


class Aplicacion(Adw.Application):
    def __init__(
        self, unica: bool = True, dictar_al_abrir: bool = False, segundo_plano: bool = False
    ) -> None:
        # Única: abrir `ce-ce` con la ventana ya abierta la trae al frente. Las
        # pruebas corren aparte (`unica=False`): si no, con Ce.Ce abierto le
        # pasaban el control a esa ventana y se quedaban esperando.
        banderas = Gio.ApplicationFlags.DEFAULT_FLAGS
        if not unica:
            banderas |= Gio.ApplicationFlags.NON_UNIQUE
        super().__init__(application_id=APP_ID, flags=banderas)
        # `ce-ce --dictar` sin ninguna ventana abierta: se abre y se escucha.
        self._dictar_al_abrir = dictar_al_abrir
        # Arrancar sin mostrar la ventana: lo que hace el inicio de sesión (Fase 6).
        self._segundo_plano = segundo_plano
        self._config = configuracion.Config()
        self._aviso_de_configuracion = ""

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        estilo.aplicar()
        _usar_el_icono()
        self._leer_la_configuracion()
        # Antes de crear la ventana: que ya aparezca con sus colores.
        tema.aplicar(self._config.general.tema)
        # Salir cierra la ventana en vez de terminar de golpe: así pasa por la
        # pregunta de guardar la charla.
        for nombre, funcion in (
            ("acerca-de", self._acerca_de),
            ("salir", self._salir),
            # La que activa `ce-ce --dictar` desde afuera (el atajo Super+C).
            ("dictar", self._dictar),
        ):
            accion = Gio.SimpleAction.new(nombre, None)
            accion.connect("activate", lambda _a, _p, f=funcion: f())
            self.add_action(accion)
        self.set_accels_for_action("win.nueva-charla", ["<Control>n"])
        self.set_accels_for_action("app.salir", ["<Control>q"])
        self.set_accels_for_action("win.guardar", ["<Control>s"])
        self.set_accels_for_action("win.mostrar-charlas", ["F9"])
        self.set_accels_for_action("win.callar", ["<Control><Shift>s"])
        self.set_accels_for_action("win.dictar", ["<Control><Shift>d"])
        self.set_accels_for_action("win.preferencias", ["<Control>comma"])

    def do_activate(self) -> None:
        # Una sola ventana: dos charlas a la vez con el mismo modelo local sólo
        # se harían esperar entre sí.
        ventana = self._ventana() or VentanaDeCharla(self, self._config)
        if self._segundo_plano:
            # Viva pero escondida; abrir `ce-ce` otra vez la muestra.
            self._segundo_plano = False
        else:
            ventana.present()
        if self._dictar_al_abrir:
            self._dictar_al_abrir = False

            def empezar() -> bool:
                ventana.dictado.empezar()
                return False

            GLib.timeout_add(800, empezar)
        if self._aviso_de_configuracion:
            dialogo = Adw.AlertDialog(
                heading="No se pudo leer la configuración",
                body=self._aviso_de_configuracion,
            )
            dialogo.add_response("bueno", "Entendido")
            dialogo.present(ventana)
            self._aviso_de_configuracion = ""

    def _ventana(self) -> VentanaDeCharla | None:
        """La de charla, esté a la vista o escondida (con la ventana cerrada,
        `active_window` no siempre la devuelve)."""
        for ventana in self.get_windows():
            if isinstance(ventana, VentanaDeCharla):
                return ventana
        return None

    def _dictar(self) -> None:
        ventana = self._ventana()
        if ventana is None:
            self._dictar_al_abrir = True
            self.activate()
            return
        # Super+C con la ventana escondida o minimizada: aparece, así se ve
        # qué se dictó.
        ventana.traer_al_frente()
        ventana.dictado.alternar()

    def _salir(self) -> None:
        ventana = self._ventana()
        if ventana is None:
            self.quit()
            return
        # Salir del todo: si hay algo sin guardar, la pregunta tiene que verse.
        ventana.saliendo = True
        if not ventana.get_visible():
            ventana.present()
        ventana.close()

    def _leer_la_configuracion(self) -> None:
        """Un TOML roto no impide arrancar: se avisa y se usan los valores de fábrica."""
        try:
            self._config = configuracion.cargar()
        except configuracion.ConfigError as error:
            log.warning("%s", error)
            self._aviso_de_configuracion = str(error)

    def _acerca_de(self) -> None:
        Adw.AboutDialog(
            application_name=APP_TITULO,
            application_icon=APP_ID,
            version=VERSION,
            developer_name="Luckcastell",
            comments=(
                f"{NOMBRE_ASISTENTE}, un asistente personal con un modelo de IA local. "
                f"Modelo: {self._config.cerebro.modelo}."
            ),
        ).present(self.props.active_window)


def _usar_el_icono() -> None:
    """El ícono «CC» en la ventana y el «Acerca de» (Fase 7).

    Instalada, GNOME lo encuentra en ~/.local/share/icons; desde el repositorio
    se le dice dónde está, para verlo igual sin instalar.
    """
    from gi.repository import Gdk, Gtk

    from ce_ce.sysint.instalacion import icono_del_paquete

    pantalla = Gdk.Display.get_default()
    if pantalla is not None:
        Gtk.IconTheme.get_for_display(pantalla).add_search_path(str(icono_del_paquete().parent))
    Gtk.Window.set_default_icon_name(APP_ID)


def correr(argv: list[str], dictar: bool = False, segundo_plano: bool = False) -> int:
    return int(Aplicacion(dictar_al_abrir=dictar, segundo_plano=segundo_plano).run(argv))


def dictar_en_la_abierta() -> bool:
    """Le pide a la ventana abierta que empiece o deje de escuchar.

    Por D-Bus, con la interfaz de acciones que exporta toda GApplication. Es
    síncrono a propósito: el comando termina enseguida y un pedido asíncrono
    se perdería al salir. False si no hay ninguna abierta.
    """
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync(
            APP_ID,
            "/" + APP_ID.replace(".", "/"),
            "org.gtk.Actions",
            "Activate",
            GLib.Variant("(sava{sv})", ("dictar", [], {})),
            None,
            Gio.DBusCallFlags.NO_AUTO_START,
            3000,
            None,
        )
    except GLib.Error:
        return False
    return True
