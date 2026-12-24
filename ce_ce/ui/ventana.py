"""La ventana de charla con Cece (PLAN.md §8).

La ventana no sabe nada del modelo ni de la seguridad: le habla a una `Charla`
y dibuja lo que la charla le cuenta. Los avisos llegan desde el hilo de
trabajo; `_OyenteGtk` los pasa al hilo de la interfaz con `GLib.idle_add`, que
respeta el orden en que llegaron.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import replace

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango  # noqa: E402

from ce_ce import APP_TITULO, NOMBRE_ASISTENTE  # noqa: E402
from ce_ce.core import config as configuracion  # noqa: E402
from ce_ce.core.cerebro.enrutador import Enrutador  # noqa: E402
from ce_ce.core.cerebro.factory import crear_motor  # noqa: E402
from ce_ce.core.cerebro.motor import Motor  # noqa: E402
from ce_ce.core.charla import Charla, Estado  # noqa: E402
from ce_ce.core.config import Config  # noqa: E402
from ce_ce.core.conversacion import (  # noqa: E402
    Entrada,
    Origen,  # noqa: E402
    Quien,
)
from ce_ce.core.despertar import PALABRA  # noqa: E402
from ce_ce.core.herramientas.nube import Nube  # noqa: E402
from ce_ce.core.herramientas.registro import Registro  # noqa: E402
from ce_ce.core.herramientas.sistema import registro_de_fabrica  # noqa: E402
from ce_ce.core.herramientas.todas import por_tema  # noqa: E402
from ce_ce.core.historial import Historial  # noqa: E402
from ce_ce.core.memoria import Memoria, para_el_prompt  # noqa: E402
from ce_ce.core.seguridad import pin  # noqa: E402
from ce_ce.core.seguridad.guardian import PedidoConfirmacion  # noqa: E402
from ce_ce.core.vigilancia import Vigilancias  # noqa: E402
from ce_ce.sysint import autoarranque, equipo  # noqa: E402
from ce_ce.sysint.comando import este_comando  # noqa: E402
from ce_ce.sysint.eco import CancelacionDeEco, EcoNoDisponible  # noqa: E402
from ce_ce.sysint.gmail import GmailDeGoogle  # noqa: E402
from ce_ce.sysint.google_agenda import CalendarioDeGoogle, TareasDeGoogle  # noqa: E402
from ce_ce.sysint.notificaciones import notificar  # noqa: E402
from ce_ce.sysint.osm import OpenStreetMap  # noqa: E402
from ce_ce.ui import tema as temas  # noqa: E402
from ce_ce.ui.actualizacion import ControlDeActualizacion  # noqa: E402
from ce_ce.ui.avisos import ControlDeAvisos  # noqa: E402
from ce_ce.ui.barras import atrapar_en_asas, sin_maximizar_con_doble_clic  # noqa: E402
from ce_ce.ui.charlas import (  # noqa: E402
    PanelDeCharlas,
    confirmar_borrado,
    pedir_nombre,
    preguntar_si_guardar,
)
from ce_ce.ui.dictado import ControlDeDictado  # noqa: E402
from ce_ce.ui.mensajes import (  # noqa: E402
    Aviso,
    LineaDeAccion,
    MensajeDeCece,
    MensajeDelUsuario,
    TarjetaDeConfirmacion,
    TarjetaDeEleccion,
)
from ce_ce.ui.preferencias import PreferenciasDeVoz  # noqa: E402
from ce_ce.ui.voz import ControlDeVoz  # noqa: E402

log = logging.getLogger(__name__)

# A cuántos píxeles del final se considera que se está leyendo lo último: si se
# subió más, lo nuevo no arrastra la vista hacia abajo.
_PEGADO_AL_FINAL = 60
# Hasta qué alto crece la caja de texto antes de desplazarse.
ALTO_MAXIMO_DEL_TEXTO = 160
_MARGEN_DEL_TEXTO = 4
# Una línea del texto más los márgenes de arriba y abajo, medido con la letra
# del sistema. Si la letra cambia de tamaño, el texto de una línea se desplaza
# un pelo en vez de cortarse.
_ALTO_DE_UNA_LINEA = 26


class VentanaDeCharla(Adw.ApplicationWindow):
    def __init__(
        self,
        aplicacion: Adw.Application,
        config: Config,
        motor: Motor | None = None,
        registro: Registro | None = None,
        historial: Historial | None = None,
        voz: ControlDeVoz | None = None,
        dictado: ControlDeDictado | None = None,
        memoria: Memoria | None = None,
    ) -> None:
        super().__init__(application=aplicacion, title=APP_TITULO)
        self.set_default_size(560, 760)
        self._config = config
        self._historial = historial if historial is not None else Historial()
        self._mensaje_actual: MensajeDeCece | None = None
        self._tarjeta: TarjetaDeConfirmacion | TarjetaDeEleccion | None = None
        self._bienvenida: Gtk.Widget | None = None
        # Si la vista sigue lo último que llega. Lo apaga sólo un desplazamiento
        # de la persona (rueda, barra, Page Up), nunca uno hecho por la ventana.
        self._siguiendo = True
        self._desplazando_yo = False
        self._preparando = True
        # La ventana apareció porque la llamaron por su nombre con la ventana
        # cerrada: si después no piden nada, se vuelve a cerrar sola.
        # Cómo estaba la ventana cuando la llamaron por su nombre («escondida» o
        # «minimizada»): si después no piden nada, vuelve a quedar así.
        self._abierta_por_la_voz = ""
        # Preferencias, mientras está abierta.
        self._preferencias: PreferenciasDeVoz | None = None
        self._ajuste_pendiente = False
        # Verdadero una vez resuelto qué hacer con lo no guardado: el cierre sigue.
        self._cierre_resuelto = False
        # Avisos que llegaron antes de que existiera la barra donde se muestran.
        self._avisos_pendientes: list[str] = []
        # Verdadero cuando se pidió salir del todo (Ctrl+Q): cerrar ya no esconde.
        self.saliendo = False
        self._ya_aviso_que_sigue = False
        # Lo que recuerda entre charlas y los recordatorios (Fase 6).
        self.memoria = memoria if memoria is not None else Memoria()
        # Lo que espera que termine, para avisar: sólo mientras Ce.Ce está viva.
        self.vigilancias = Vigilancias()
        # Uno solo, así lo ya consultado en OpenStreetMap vale aunque se rearmen
        # las herramientas (se prendió internet, por ejemplo).
        self._mapas = OpenStreetMap()

        self.voz = voz or ControlDeVoz(
            config, al_cambiar=self._actualizar_voz, al_fallar=self._avisar
        )
        self.dictado = dictado or ControlDeDictado(
            config,
            al_texto=self.recibir_dictado,
            al_cambiar=self._actualizar_dictado,
            al_fallar=self._avisar,
            al_oir_una_voz=self._al_oir_una_voz,
            al_despertar=self._al_despertar,
            al_no_pidieron_nada=self._al_no_pidieron_nada,
        )
        # Con parlantes, para poder cortarla hablándole encima (Fase 5).
        self._eco = CancelacionDeEco()
        # Sin un registro a mano (las pruebas traen el suyo), todas las
        # herramientas, y el enrutador elige cuáles ofrecer en cada pedido.
        enrutador = None if registro is not None else self._armar_enrutador()
        self.charla = Charla(
            motor or crear_motor(config.cerebro),
            registro or registro_de_fabrica(self.memoria, self.vigilancias),
            # La de ahora: se puede cambiar desde Preferencias.
            lambda escrito: pin.verificar(escrito, self._config.seguridad.pin_hash),
            _OyenteGtk(self),
            historial=self._historial,
            intentos=config.seguridad.intentos,
            autoguardado=config.charlas.autoguardado,
            recuerdos=lambda: para_el_prompt(self.memoria.recuerdos()),
            enrutador=enrutador,
            claude=config.claude,
        )
        self._con_enrutador = enrutador is not None
        self.actualizacion = ControlDeActualizacion(
            self._ofrecer_actualizacion, self._actualizacion_terminada
        )
        self.avisos = ControlDeAvisos(
            self.memoria, config, self.avisar_por_su_cuenta, self.vigilancias
        )

        self._armar()
        for pendiente in self._avisos_pendientes:
            self._avisar(pendiente)
        self._avisos_pendientes.clear()
        self._actualizar_voz()
        self._actualizar_dictado()
        self._mostrar_charla_vacia()
        for error in (self._historial.error, self.memoria.error):
            if error:
                self._lista.append(Aviso(Entrada(Quien.AVISO, error)))
        self._refrescar_panel()
        self._actualizar_estado(Estado.LISTA)
        self.connect("close-request", self._al_cerrar)
        threading.Thread(target=self._precargar, name="precarga", daemon=True).start()

    # --- Armado ----------------------------------------------------------------

    def _armar(self) -> None:
        self._titulo = Adw.WindowTitle(title=APP_TITULO)
        cabecera = Adw.HeaderBar(title_widget=self._titulo)

        self._boton_panel = Gtk.ToggleButton(
            icon_name="sidebar-show-symbolic", tooltip_text="Charlas guardadas (F9)"
        )
        cabecera.pack_start(self._boton_panel)
        self._boton_nueva = Gtk.Button(
            icon_name="list-add-symbolic",
            tooltip_text="Nueva charla (Ctrl+N)",
            action_name="win.nueva-charla",
        )
        cabecera.pack_start(self._boton_nueva)

        menu = Gtk.PopoverMenu.new_from_model(_menu_principal())
        # Arriba del menú, los tres botones del tema, como en las aplicaciones
        # de GNOME. Los mismos que en Preferencias → General.
        self._moviendo_tema = False
        self._tema_del_menu = temas.selector(self._config.general.tema)
        self._tema_del_menu.set_halign(Gtk.Align.CENTER)
        self._tema_del_menu.connect(
            "notify::active-name", lambda _g, _p: self._elegir_tema_en_el_menu()
        )
        menu.add_child(self._tema_del_menu, "tema")
        cabecera.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", popover=menu))

        # Por dónde habla Cece; tocándolo, las preferencias de la voz.
        self._icono_salida = Gtk.Image()
        self._etiqueta_salida = Gtk.Label(ellipsize=Pango.EllipsizeMode.END, max_width_chars=14)
        contenido = Gtk.Box(spacing=6)
        contenido.append(self._icono_salida)
        contenido.append(self._etiqueta_salida)
        self._boton_salida = Gtk.Button(child=contenido, action_name="win.preferencias")
        self._boton_salida.add_css_class("flat")
        self._boton_callar = Gtk.Button(
            icon_name="audio-volume-muted-symbolic",
            tooltip_text="Callar (Ctrl+Shift+S)",
            action_name="win.callar",
            visible=False,
        )
        self._boton_guardar = Gtk.Button(
            icon_name="document-save-symbolic",
            tooltip_text="Guardar la charla (Ctrl+S)",
            action_name="win.guardar",
        )
        cabecera.pack_end(self._boton_guardar)
        cabecera.pack_end(self._boton_callar)
        cabecera.pack_end(self._boton_salida)

        self._lista = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=10,
            margin_top=12,
            margin_bottom=12,
            margin_start=12,
            margin_end=12,
        )
        self._desplazable = Gtk.ScrolledWindow(
            vexpand=True,
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            child=Adw.Clamp(maximum_size=760, child=self._lista),
        )
        # El Viewport que arma el ScrolledWindow sigue al foco, y el campo de la
        # contraseña lo toma antes de que GTK sepa dónde queda: la vista saltaba
        # arriba de todo al aparecer la tarjeta. El seguimiento lo maneja la ventana.
        self._desplazable.get_child().set_scroll_to_focus(False)
        ajuste = self._desplazable.get_vadjustment()
        ajuste.connect("value-changed", self._al_desplazar)
        ajuste.connect("changed", self._al_crecer)

        self._pensando = Gtk.Box(spacing=8, halign=Gtk.Align.START, margin_start=4)
        self._pensando.append(Adw.Spinner())
        self._pensando.append(Gtk.Label(label=f"{NOMBRE_ASISTENTE} está pensando…"))
        self._pensando.add_css_class("meta")

        vista = Adw.ToolbarView(content=self._desplazable)
        vista.add_top_bar(cabecera)
        abajo = self._armar_entrada()
        vista.add_bottom_bar(abajo)
        # El doble clic en las barras maximizaba la ventana (ui/barras.py). En
        # la barra misma y en el padre de su asa: el asa es más grande que la
        # barra (el margen alrededor de la caja de escribir también maximizaba).
        self._barras = (cabecera, abajo)
        for barra in self._barras:
            sin_maximizar_con_doble_clic(barra)
        # Y cada diálogo que se abra (Preferencias, «¿Guardar la charla?»…): la
        # hoja entera es un asa (ui/barras.py).
        self.connect("notify::visible-dialog", lambda _v, _p: self._atrapar_en_el_dialogo())

        self.panel = PanelDeCharlas(self._cambiar_autoguardado)
        self.panel.interruptor.set_active(self.charla.autoguardado)
        self._dividida = Adw.OverlaySplitView(sidebar=self.panel, content=vista)
        self._dividida.bind_property(
            "show-sidebar",
            self._boton_panel,
            "active",
            GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE,
        )
        # Angosta, el panel se superpone a la charla; ancha, va al costado.
        angosta = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 720sp"))
        angosta.add_setter(self._dividida, "collapsed", True)
        # Angosta, la cabecera no alcanza para el nombre de la salida: queda el
        # ícono, y el nombre en el globo de ayuda.
        angosta.add_setter(self._etiqueta_salida, "visible", False)
        self.add_breakpoint(angosta)
        self._avisos = Adw.ToastOverlay(child=self._dividida)
        self.set_content(self._avisos)
        # Todas las asas de la ventana (las barras, el panel), también las que
        # libadwaita arme recién al mostrarla.
        atrapar_en_asas(self)
        self.connect("map", lambda _v: atrapar_en_asas(self))

        self._accion("nueva-charla", lambda: self.cambiar_de_charla(None))
        self._accion("guardar", lambda: self.guardar())
        self._accion("mostrar-charlas", self._alternar_panel)
        self._accion("callar", lambda: self.voz.voz.callar())
        self._accion("dictar", lambda: self.dictado.alternar())
        self._accion("preferencias", self._abrir_preferencias)
        self._accion_con_id("abrir-charla", self.cambiar_de_charla)
        self._accion_con_id("renombrar-charla", self._renombrar)
        self._accion_con_id("borrar-charla", self._borrar)

    def _accion(self, nombre: str, funcion: Callable[[], None]) -> None:
        accion = Gio.SimpleAction.new(nombre, None)
        accion.connect("activate", lambda _a, _p: funcion())
        self.add_action(accion)

    def _accion_con_id(self, nombre: str, funcion: Callable[[int], None]) -> None:
        accion = Gio.SimpleAction.new(nombre, GLib.VariantType.new("x"))
        accion.connect("activate", lambda _a, valor: funcion(valor.get_int64()))
        self.add_action(accion)

    def _alternar_panel(self) -> None:
        self._boton_panel.set_active(not self._boton_panel.get_active())

    def _armar_entrada(self) -> Gtk.Widget:
        self._texto = Gtk.TextView(
            wrap_mode=Gtk.WrapMode.WORD_CHAR,
            accepts_tab=False,
            top_margin=_MARGEN_DEL_TEXTO,
            bottom_margin=_MARGEN_DEL_TEXTO,
            left_margin=_MARGEN_DEL_TEXTO,
        )
        self._texto.get_buffer().connect("changed", lambda _b: self._al_cambiar_texto())
        teclas = Gtk.EventControllerKey()
        teclas.connect("key-pressed", self._al_apretar_en_el_texto)
        self._texto.add_controller(teclas)

        # El alto de la caja lo fija `min_content_height`: el del texto, hasta
        # ALTO_MAXIMO_DEL_TEXTO. La barra está siempre en automático, y el CSS le
        # quita el mínimo de ~54 px que impone (ui/estilo.py). Así, si la medida
        # llega tarde, el texto se desplaza un instante adentro de la caja; con
        # la barra apagada, en cambio, la caja saltaba al alto de todo lo pegado.
        self._desplazable_del_texto = Gtk.ScrolledWindow(
            child=self._texto,
            hexpand=True,
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            vscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
            min_content_height=_ALTO_DE_UNA_LINEA,
        )
        desplazable = self._desplazable_del_texto
        self._sugerencia = Gtk.Label(
            label=f"Escribile a {NOMBRE_ASISTENTE}…",
            xalign=0,
            valign=Gtk.Align.START,
            can_target=False,
            margin_start=_MARGEN_DEL_TEXTO,
            margin_top=_MARGEN_DEL_TEXTO,
        )
        self._sugerencia.add_css_class("dim-label")
        superpuesto = Gtk.Overlay(child=desplazable)
        superpuesto.add_overlay(self._sugerencia)
        caja = Gtk.Box(hexpand=True)
        caja.add_css_class("caja-de-texto")
        caja.append(superpuesto)

        self._microfono = Gtk.Button(
            icon_name="audio-input-microphone-symbolic",
            valign=Gtk.Align.END,
            action_name="win.dictar",
        )
        self._microfono.add_css_class("circular")
        # Enviar solo lo dictado, o dejarlo en la caja para revisarlo.
        self._modo_dictado = Gtk.ToggleButton(
            active=self._config.dictado.enviar_solo, valign=Gtk.Align.END
        )
        self._modo_dictado.add_css_class("flat")
        self._modo_dictado.connect("toggled", lambda b: self._cambiar_modo_dictado(b.get_active()))

        self._enviar = Gtk.Button(valign=Gtk.Align.END)
        self._enviar.add_css_class("circular")
        self._enviar.connect("clicked", lambda _b: self._al_tocar_enviar())

        barra = Gtk.Box(spacing=8, margin_top=8, margin_bottom=10, margin_start=10, margin_end=10)
        barra.append(caja)
        barra.append(self._modo_dictado)
        barra.append(self._microfono)
        barra.append(self._enviar)
        return Adw.Clamp(maximum_size=760, child=barra)

    def _mostrar_charla_vacia(self) -> None:
        self._vaciar_la_vista()
        self._bienvenida = Gtk.Label(
            label=f"Hola, soy {NOMBRE_ASISTENTE}.\nEscribime lo que necesites.",
            justify=Gtk.Justification.CENTER,
            vexpand=True,
            valign=Gtk.Align.CENTER,
        )
        self._bienvenida.add_css_class("title-2")
        self._bienvenida.add_css_class("dim-label")
        self._lista.append(self._bienvenida)

    def _vaciar_la_vista(self) -> None:
        while (hijo := self._lista.get_first_child()) is not None:
            self._lista.remove(hijo)
        self._bienvenida = None
        self._tarjeta = None
        self._mensaje_actual = None

    # --- Lo que hace la persona -------------------------------------------------

    def enviar(self, texto: str, origen: Origen = Origen.ESCRITO) -> bool:
        """Manda un mensaje. Devuelve False si no se pudo (vacío u ocupada)."""
        if not texto.strip() or self.charla.ocupada:
            return False
        # Al mandar algo, se quiere ver la respuesta: la vista vuelve abajo. Y lo
        # que Cece estuviera diciendo, se corta.
        self._siguiendo = True
        self._ir_al_final()
        self.voz.voz.empezar_turno(self.charla.pide_una_accion(texto))
        threading.Thread(
            target=self.charla.enviar, args=(texto, origen), name="charla", daemon=True
        ).start()
        return True

    # --- El dictado -----------------------------------------------------------------

    def recibir_dictado(self, texto: str) -> None:
        """Una frase dictada: se manda sola, o va a la caja para revisarla."""
        self._abierta_por_la_voz = ""  # pidieron algo: queda abierta
        if self._config.dictado.enviar_solo and not self.charla.ocupada:
            # Una frase, un mensaje: el micrófono se cierra y Cece contesta.
            self.dictado.detener()
            self.enviar(texto, Origen.VOZ)
            return
        buffer = self._texto.get_buffer()
        separador = " " if buffer.get_char_count() else ""
        buffer.insert(buffer.get_end_iter(), separador + texto)

    def _al_despertar(self) -> None:
        """La llamaron por su nombre: la ventana aparece, esté cerrada o minimizada."""
        como_estaba = self.traer_al_frente()
        if como_estaba:
            self._abierta_por_la_voz = como_estaba

    def _atrapar_en_el_dialogo(self) -> None:
        dialogo = self.get_visible_dialog()
        if dialogo is None:
            return

        # Su hoja se arma al mostrarlo: un instante después.
        def atrapar() -> bool:
            atrapar_en_asas(dialogo)
            return False

        GLib.idle_add(atrapar)

    def traer_al_frente(self) -> str:
        """Que se vea: escondida, minimizada o tapada. Devuelve cómo estaba
        («escondida», «minimizada» o vacío si ya estaba a la vista o sólo tapada).

        En Wayland una aplicación no puede desminimizarse: `present()` no
        alcanza (probado el 25/09/2026, queda suspendida). Una ventana que se
        vuelve a mostrar, sí aparece.
        """
        if not self.get_visible():
            self.present()
            return "escondida"
        if self.is_active():
            return ""
        superficie = self.get_surface()
        estado = superficie.get_state() if isinstance(superficie, Gdk.Toplevel) else 0
        minimizada = bool(estado & (Gdk.ToplevelState.MINIMIZED | Gdk.ToplevelState.SUSPENDED))
        self.set_visible(False)
        self.present()
        return "minimizada" if minimizada else ""

    def _al_no_pidieron_nada(self) -> None:
        """La llamaron sola y no dijeron nada: vuelve a como estaba. Escondida,
        se cierra como con la X (no Ctrl+Q); minimizada, se minimiza.

        Sólo si la trajo la voz y nadie empezó a usarla mientras tanto.
        """
        como_estaba, self._abierta_por_la_voz = self._abierta_por_la_voz, ""
        escribiendo = self._texto.get_buffer().get_char_count() > 0
        if not como_estaba or not self.get_visible() or self.charla.ocupada or escribiendo:
            return
        if como_estaba == "minimizada":
            self.minimize()
        else:
            self.close()

    def _cambiar_modo_dictado(self, enviar_solo: bool) -> None:
        if enviar_solo != self._config.dictado.enviar_solo:
            self._config = replace(
                self._config, dictado=replace(self._config.dictado, enviar_solo=enviar_solo)
            )
            configuracion.guardar(self._config)
        self._actualizar_dictado()

    def _al_oir_una_voz(self) -> None:
        """Le hablaron encima: Cece se calla y escucha (Fase 5).

        Con parlantes y sin cancelación de eco, la voz que se oye puede ser la
        suya: ahí no se corta, o se cortaría sola en cada frase.
        """
        if not self.voz.leyendo:
            return
        if self._eco.encendida or self.voz.por_auriculares():
            self.voz.voz.callar()

    def _actualizar_dictado(self) -> None:
        if not hasattr(self, "_microfono"):
            return
        escuchando = self.dictado.escuchando
        # Apretando para hablar, Cece no habla mientras escucha: se oiría a sí
        # misma. En escucha continua el micrófono está siempre abierto, y
        # callarla ahí la dejaba muda para siempre: habla, y lo que la protege
        # de oírse es la cancelación de eco o los auriculares.
        self.voz.voz.en_pausa = escuchando and not self.dictado.continua
        if self.dictado.dormida:
            # Escuchando de fondo: no es lo mismo que estar atendiendo un pedido.
            self._microfono.remove_css_class("destructive-action")
            self._microfono.set_tooltip_text(
                f"Escuchando por si la llamás. Decí «{PALABRA}…» o tocá para hablarle ya "
                "(Ctrl+Shift+D)"
            )
        elif escuchando:
            self.voz.voz.callar()
            self._microfono.add_css_class("destructive-action")
            self._microfono.set_tooltip_text(
                "Escuchando… tocá para dejar de escuchar (Ctrl+Shift+D)"
            )
        else:
            self._microfono.remove_css_class("destructive-action")
            self._microfono.set_tooltip_text(
                "Hablarle a Cece (Ctrl+Shift+D, o Super+C desde cualquier lado)"
            )
        enviar_solo = self._config.dictado.enviar_solo
        # Con texto y no sólo un ícono: un avioncito al lado del botón de enviar
        # no se entendía (el usuario buscaba un lápiz que no aparecía).
        self._modo_dictado.set_child(
            _icono_y_texto(
                "mail-send-symbolic" if enviar_solo else "document-edit-symbolic",
                "Enviar solo" if enviar_solo else "Revisar",
            )
        )
        self._modo_dictado.set_tooltip_text(
            "Lo dictado se envía solo. Tocá para revisarlo antes de enviar."
            if enviar_solo
            else "Lo dictado queda en la caja para revisar. Tocá para que se envíe solo."
        )
        self._ajustar_eco()
        self._actualizar_titulo()

    def _ajustar_eco(self) -> None:
        """Prende o apaga la cancelación de eco según haga falta.

        Hace falta sólo con la escucha continua y los parlantes: con auriculares
        la voz de Cece no vuelve al micrófono. Mientras está prendida, Cece habla
        por la salida del cancelador y el dictado graba del micrófono limpio.
        """
        hace_falta = (
            self.dictado.continua
            and self._config.audio.cancelar_eco
            and not self.voz.por_auriculares()
        )
        deseados = (self._config.audio.microfono, self._config.audio.salida)
        if hace_falta and self._eco.encendida and self._eco.destinos != deseados:
            # Se eligió otra salida u otro micrófono con la cancelación andando:
            # seguía apuntando a los de antes, y Cece hablaba y escuchaba por
            # ahí (23/09/2026). Se baja y se vuelve a armar con los nuevos.
            self.voz.forzar_salida("")
            self.dictado.forzar_microfono("")
            self._eco.apagar()
        if hace_falta == self._eco.encendida:
            return
        if hace_falta:
            try:
                microfono, salida = self._eco.encender(
                    self._config.audio.microfono, self._config.audio.salida
                )
            except EcoNoDisponible as error:
                log.warning("Sin cancelación de eco: %s", error)
                self._avisar(f"{error} Cece se va a cortar sola si le hablás encima.")
                return
            self.voz.forzar_salida(salida)
            self.dictado.forzar_microfono(microfono)
            return
        # Primero se vuelve a los dispositivos de verdad, y recién ahí se
        # bajan los nodos: al revés, quedarían apuntando a lo que ya no está.
        self.voz.forzar_salida("")
        self.dictado.forzar_microfono("")
        self._eco.apagar()

    # --- Las charlas guardadas -------------------------------------------------------

    def cambiar_de_charla(self, charla_id: int | None) -> None:
        """Abre una guardada, o una nueva si es None. Pregunta si hay algo sin guardar."""
        if self.charla.ocupada:
            self._avisar(f"Esperá a que {NOMBRE_ASISTENTE} termine de contestar.")
            return
        if charla_id is not None and charla_id == self.charla.id:
            self._dividida.set_show_sidebar(self._dividida.get_collapsed() is False)
            return

        def cambiar() -> None:
            self.voz.voz.callar()
            if charla_id is None:
                self.charla.nueva_charla()
                self._mostrar_charla_vacia()
            else:
                self._abrir(charla_id)
            self._refrescar_panel()
            self._actualizar_estado(self.charla.estado)
            if self._dividida.get_collapsed():
                self._dividida.set_show_sidebar(False)

        self._antes_de_dejar_la_charla("cambiás de charla", cambiar)

    def guardar(self, despues: Callable[[], None] | None = None) -> None:
        """Guarda la charla; si es nueva, pide nombre. `despues` corre si se guardó."""
        if self.charla.ocupada or not self.charla.entradas:
            return
        if not self.charla.puede_guardar:
            self._avisar("No se puede guardar: el archivo de charlas no se pudo abrir.")
            return
        if self.charla.id is not None:
            self._guardar_con(None, despues)
            return
        self._dialogo = pedir_nombre(
            self,
            "Guardar la charla",
            self.charla.nombre_sugerido(),
            "Guardar",
            lambda nombre: self._guardar_con(nombre, despues),
        )

    def _guardar_con(self, nombre: str | None, despues: Callable[[], None] | None) -> None:
        if self.charla.guardar(nombre):
            self._avisar(f"Guardada: «{self.charla.nombre}»")
            self._refrescar_panel()
            self._actualizar_titulo()
            if despues is not None:
                despues()
        else:
            self._avisar("No se pudo guardar la charla.")

    def _antes_de_dejar_la_charla(self, motivo: str, seguir: Callable[[], None]) -> None:
        """Si hay algo que se perdería, pregunta; si no (o con autoguardado), sigue."""
        if not (self.charla.sin_guardar and self.charla.entradas):
            seguir()
            return
        if self.charla.autoguardado:
            self._guardar_con(None, seguir)
            return

        def decidir(respuesta: str) -> None:
            if respuesta == "guardar":
                self.guardar(despues=seguir)
            elif respuesta == "descartar":
                seguir()

        self._dialogo = preguntar_si_guardar(self, motivo, decidir)

    def _abrir(self, charla_id: int) -> None:
        abierta = self.charla.abrir(charla_id)
        if abierta is None:
            self._avisar("No se pudo abrir esa charla.")
            return
        self._vaciar_la_vista()
        for entrada in abierta.entradas:
            self._lista.append(_widget_para(entrada))
        self._siguiendo = True
        GLib.idle_add(_una_vez(self._ir_al_final))

    def _renombrar(self, charla_id: int) -> None:
        actual = next((c for c in self.charla.listar() if c.id == charla_id), None)
        if actual is None:
            return

        def renombrar(nombre: str) -> None:
            self.charla.renombrar(charla_id, nombre)
            self._refrescar_panel()
            self._actualizar_titulo()

        self._dialogo = pedir_nombre(
            self, "Renombrar la charla", actual.nombre, "Renombrar", renombrar
        )

    def _borrar(self, charla_id: int) -> None:
        actual = next((c for c in self.charla.listar() if c.id == charla_id), None)
        if actual is None:
            return

        def borrar() -> None:
            era_la_abierta = charla_id == self.charla.id
            self.charla.borrar(charla_id)
            if era_la_abierta and not self.charla.ocupada:
                # Borrada la que estaba abierta, no queda en pantalla a medias
                # y sin guardar: se pasa a una charla nueva (pedido del usuario,
                # 30/09/2026). Se borró a propósito: no se pregunta si guardarla.
                self.charla.sin_guardar = False
                self.cambiar_de_charla(None)
            self._refrescar_panel()
            self._actualizar_titulo()
            self._avisar(f"Borrada: «{actual.nombre}»")

        self._dialogo = confirmar_borrado(self, actual.nombre, borrar)

    def _cambiar_autoguardado(self, activo: bool) -> None:
        if activo == self.charla.autoguardado:
            return
        self.charla.autoguardado = activo
        self._config = replace(
            self._config, charlas=replace(self._config.charlas, autoguardado=activo)
        )
        configuracion.guardar(self._config)
        # Al prenderlo, lo que ya se habló también queda guardado.
        if activo and self.charla.sin_guardar and not self.charla.ocupada:
            self._guardar_con(None, None)
        self._actualizar_titulo()

    # --- La voz -------------------------------------------------------------------

    def _abrir_preferencias(self) -> None:
        self.mostrar_preferencias()

    def mostrar_preferencias(self) -> PreferenciasDeVoz:
        dialogo = PreferenciasDeVoz(
            self._config,
            self.voz,
            self._cambiar_preferencias,
            self.dictado,
            self.memoria,
            verificar_pin=lambda escrito: pin.verificar(escrito, self._config.seguridad.pin_hash),
            uso_de_claude=lambda: self.charla.uso_de_claude,
            al_cambiar_autoguardado=self._autoguardado_desde_preferencias,
            actualizar=self._actualizar,
        )
        # Para mostrarle un tema que cambie mientras está abierta (por la voz).
        self._preferencias = dialogo
        dialogo.connect("closed", lambda _d: setattr(self, "_preferencias", None))
        dialogo.present(self)
        return dialogo

    def _autoguardado_desde_preferencias(self, activo: bool) -> None:
        """El mismo interruptor que el del panel de charlas: los dos van juntos."""
        self.panel.interruptor.set_active(activo)  # llama a _cambiar_autoguardado

    def _cambiar_preferencias(self, nueva: Config) -> None:
        anterior = self._config
        # El autoguardado lo maneja el panel (y Preferencias, por él): el que
        # trae Preferencias puede ser viejo.
        self._config = replace(nueva, charlas=self._config.charlas)
        configuracion.guardar(self._config)
        if anterior.cerebro != self._config.cerebro and self._con_enrutador:
            # Otro modelo local: se usa desde el próximo pedido.
            self.charla.cambiar_motor(crear_motor(self._config.cerebro))
            if not self._config.claude.usar:
                self._preparando = True
                threading.Thread(target=self._precargar, name="precarga", daemon=True).start()
            self._actualizar_titulo()
        if anterior.general.tema != self._config.general.tema:
            temas.aplicar(self._config.general.tema)
            self._mostrar_tema(self._config.general.tema)
        if anterior.seguridad.intentos != self._config.seguridad.intentos:
            self.charla.cambiar_intentos(self._config.seguridad.intentos)
        if self._con_enrutador and (
            anterior.internet.permitir != self._config.internet.permitir
            or anterior.terminal.permitir != self._config.terminal.permitir
        ):
            self.charla.cambiar_enrutador(self._armar_enrutador())
        if anterior.claude != self._config.claude:
            self.charla.cambiar_claude(self._config.claude)
            if self._config.claude.usar:
                self._preparando = True
                threading.Thread(target=self._precargar, name="precarga", daemon=True).start()
            self._actualizar_titulo()
        self.voz.aplicar(self._config)
        self.dictado.aplicar(self._config)
        self.avisos.aplicar(self._config)
        self._ajustar_autoarranque()
        self._ajustar_eco()
        self._actualizar_voz()

    def _armar_enrutador(self) -> Enrutador:
        return Enrutador(
            por_tema(
                self.memoria,
                self.vigilancias,
                abrir=equipo.abrir,
                internet=self._config.internet.permitir,
                terminal=self._config.terminal.permitir,
                lectura_sin_contrasena=lambda: self._config.terminal.lectura_sin_contrasena,
                modificacion_sin_contrasena=(
                    lambda: self._config.terminal.modificacion_sin_contrasena
                ),
                tema_de_cece=self._tema_desde_la_charla,
                nubes=_nubes,
                calendario=CalendarioDeGoogle(),
                tareas=TareasDeGoogle(),
                correo=GmailDeGoogle(),
                mapas=self._mapas,
            )
        )

    # --- El tema: oscuro, claro o el del sistema ---------------------------------

    def cambiar_tema(self, tema: str) -> None:
        """Desde el menú o desde la charla. Preferencias pasa por `_cambiar_preferencias`."""
        if tema != self._config.general.tema:
            self._cambiar_preferencias(
                replace(self._config, general=replace(self._config.general, tema=tema))
            )

    def _tema_desde_la_charla(self, tema: str) -> str:
        """Lo pide la herramienta `modo_oscuro` (de=cece), desde el hilo de la charla."""

        def cambiar() -> bool:
            self.cambiar_tema(tema)
            return False

        GLib.idle_add(cambiar)
        if tema == "sistema":
            return "Listo: Cece sigue el tema del sistema. El de la computadora no cambió."
        return f"Listo: puse a Cece en modo {tema}. El de la computadora no cambió."

    def _mostrar_tema(self, tema: str) -> None:
        """Que el menú y Preferencias (si está abierta) muestren el elegido."""
        self._moviendo_tema = True
        try:
            self._tema_del_menu.set_active_name(tema)
        finally:
            self._moviendo_tema = False
        if self._preferencias is not None:
            self._preferencias.mostrar_tema(tema)

    def _elegir_tema_en_el_menu(self) -> None:
        if not self._moviendo_tema:
            self.cambiar_tema(self._tema_del_menu.get_active_name() or "sistema")

    def _ajustar_autoarranque(self) -> None:
        """Que el `.desktop` de ~/.config/autostart diga lo mismo que Preferencias."""
        quiere = self._config.general.arrancar_al_iniciar_sesion
        try:
            if quiere and not autoarranque.instalado():
                autoarranque.instalar(este_comando())
            elif not quiere and autoarranque.instalado():
                autoarranque.quitar()
        except OSError as error:
            self._avisar(f"No se pudo cambiar el arranque con la sesión: {error}")

    def _actualizar_voz(self) -> None:
        """El indicador de salida y el botón de callar."""
        if not hasattr(self, "_boton_salida"):
            return
        disponible = self.voz.salida_disponible()
        leer = self._config.voz.leer
        if not leer:
            icono = "audio-volume-muted-symbolic"
        elif not disponible:
            icono = "audio-volume-muted-symbolic"
        else:
            icono = "audio-volume-high-symbolic"
        self._icono_salida.set_from_icon_name(icono)
        etiqueta = self.voz.etiqueta_de_salida() if leer else "Sin voz"
        self._etiqueta_salida.set_text(etiqueta)
        detalle = "" if disponible else " (desconectada: Cece sigue por escrito)"
        self._boton_salida.set_tooltip_text(f"Cece habla por: {etiqueta}{detalle}")
        self._boton_callar.set_visible(self.voz.leyendo)

    def _refrescar_panel(self) -> None:
        self.panel.mostrar(self.charla.listar(), self.charla.id)

    def _avisar(self, texto: str) -> None:
        # Un aviso puede llegar antes de que exista la barra: el dictado avisa
        # mientras la ventana se está armando. Se guarda y se muestra después;
        # perder el aviso es feo, pero no abrir la ventana es peor (pasó el
        # 22/09/2026: la escucha continua a batería dejaba a Ce.Ce sin abrir).
        if not hasattr(self, "_avisos"):
            self._avisos_pendientes.append(texto)
            return
        self._avisos.add_toast(Adw.Toast(title=texto))

    def _al_tocar_enviar(self) -> None:
        if self.charla.ocupada:
            self.charla.cortar()
            self.voz.voz.callar()
            return
        buffer = self._texto.get_buffer()
        texto = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)
        if self.enviar(texto):
            buffer.set_text("")

    def _al_apretar_en_el_texto(self, _control, tecla: int, _codigo: int, estado) -> bool:
        if tecla in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if estado & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.CONTROL_MASK):
                # Shift+Enter y Ctrl+Enter saltan de línea, como en Cece Personalizada.
                self._texto.get_buffer().insert_at_cursor("\n")
                return True
            # Con Cece ocupada, Enter no hace nada: cortar es con Esc o el botón.
            if not self.charla.ocupada:
                self._al_tocar_enviar()
            return True
        if tecla == Gdk.KEY_Escape and self.dictado.escuchando:
            self.dictado.detener()
            return True
        if tecla == Gdk.KEY_Escape and (self.charla.ocupada or self.voz.leyendo):
            # Esc corta lo que esté pasando: la respuesta, la voz, o las dos.
            if self.charla.ocupada:
                self.charla.cortar()
            self.voz.voz.callar()
            return True
        if tecla in (Gdk.KEY_Page_Up, Gdk.KEY_Page_Down, Gdk.KEY_KP_Page_Up, Gdk.KEY_KP_Page_Down):
            # El foco está en la caja de texto, pero lo que se quiere mover es la
            # charla: en una caja de una o dos líneas, Page Up no tiene sentido.
            self.desplazar_una_pagina(tecla in (Gdk.KEY_Page_Down, Gdk.KEY_KP_Page_Down))
            return True
        return False

    def desplazar_una_pagina(self, hacia_abajo: bool) -> None:
        ajuste = self._desplazable.get_vadjustment()
        paso = ajuste.get_page_size() * 0.9
        destino = ajuste.get_value() + (paso if hacia_abajo else -paso)
        fin = ajuste.get_upper() - ajuste.get_page_size()
        ajuste.set_value(max(0.0, min(destino, fin)))

    def _al_cambiar_texto(self) -> None:
        vacia = self._texto.get_buffer().get_char_count() == 0
        self._sugerencia.set_visible(vacia)
        if vacia:
            # Vacía no hace falta medir: vuelve a una línea en el acto.
            self._ajustar_alto_del_texto()
            return
        # El alto del texto se mide un momento después: GTK acomoda las líneas
        # en segundo plano, y medido en el acto da el alto de antes del cambio.
        # Con la máquina ocupada ese momento se estira, así que se mide dos veces.
        if not self._ajuste_pendiente:
            self._ajuste_pendiente = True
            GLib.timeout_add(30, self._ajustar_alto_del_texto)
            GLib.timeout_add(300, self._ajustar_alto_del_texto)

    def _ajustar_alto_del_texto(self) -> bool:
        """Hasta el tope, la caja crece con el texto; pasado el tope, se desplaza."""
        self._ajuste_pendiente = False
        # Un control programado antes de borrar todo puede llegar después: la
        # caja vacía se mira en el momento, no se confía en lo medido.
        if self._texto.get_buffer().get_char_count() == 0:
            alto = _ALTO_DE_UNA_LINEA
        else:
            ancho = self._texto.get_width() or -1
            alto = self._texto.measure(Gtk.Orientation.VERTICAL, ancho)[1]
        alto = max(_ALTO_DE_UNA_LINEA, min(alto, ALTO_MAXIMO_DEL_TEXTO))
        self._desplazable_del_texto.set_min_content_height(alto)
        return False

    def _al_cerrar(self, _ventana) -> bool:
        if self._config.general.seguir_al_cerrar and not self.saliendo:
            # Cece sigue viva: escuchando «Cece» y avisando los recordatorios.
            # La charla queda como estaba, así que no hay nada que preguntar.
            self.set_visible(False)
            if not self._ya_aviso_que_sigue:
                self._ya_aviso_que_sigue = True
                notificar(
                    f"{NOMBRE_ASISTENTE} sigue acá",
                    "Cerraste la ventana, pero sigo atenta a los recordatorios"
                    + (f" y a que digas «{PALABRA}»" if self.dictado.continua else "")
                    + ". Para salir del todo: Ctrl+Q. Se cambia en Preferencias.",
                )
            return True
        if not self._cierre_resuelto and not self.charla.ocupada:

            def cerrar_de_verdad() -> None:
                self._cierre_resuelto = True
                self.close()

            if self.charla.sin_guardar and self.charla.entradas:
                self._antes_de_dejar_la_charla("salís", cerrar_de_verdad)
                return True  # se frena el cierre hasta que se decida
        # Si había una contraseña pendiente, se cancela: nada queda autorizado
        # por cerrar la ventana.
        self.charla.cerrar()
        self.voz.cerrar()
        self.dictado.cerrar()
        self.avisos.cerrar()
        self._eco.apagar()
        self._historial.cerrar()
        self.memoria.cerrar()
        return False

    def _ofrecer_actualizacion(self, novedad: str) -> None:
        """El repositorio tiene una versión más nueva que la instalada (Fase 7)."""
        aviso = Adw.Toast(
            title=f"Hay una versión nueva de {NOMBRE_ASISTENTE}: {novedad}",
            button_label="Actualizar",
            timeout=0,
        )
        aviso.connect("button-clicked", lambda _a: self._actualizar())
        self._avisos.add_toast(aviso)
        if not (self.get_visible() and self.is_active()):
            notificar(
                f"Hay una versión nueva de {NOMBRE_ASISTENTE}",
                f"{novedad}. Abrí la ventana para actualizar, o corré ce-ce --actualizar.",
            )

    def _actualizar(self) -> None:
        self._avisar("Actualizando… tarda unos minutos, podés seguir usándola.")
        self.actualizacion.actualizar()

    def _actualizacion_terminada(self, bien: bool, detalle: str) -> None:
        if bien:
            aviso = Adw.Toast(
                title="Listo. La versión nueva se usa al reiniciar (Ctrl+Q y volvé a abrirla).",
                timeout=0,
            )
        else:
            aviso = Adw.Toast(title=f"No se pudo actualizar: {detalle}", timeout=0)
        self._avisos.add_toast(aviso)

    def avisar_por_su_cuenta(self, texto: str) -> None:
        """Un recordatorio o la batería: en la charla, en voz alta y, si no la
        están mirando, como notificación."""
        self._quitar_bienvenida()
        # En la vista, pero no en la charla: no es algo que se haya hablado y
        # no tiene por qué quedar guardado con ella.
        self._agregar_al_final(Aviso(Entrada(Quien.AVISO, f"⏰ {texto}")))
        self.voz.voz.avisar(texto)
        if not (self.get_visible() and self.is_active()):
            notificar(NOMBRE_ASISTENTE, texto)

    # --- Lo que cuenta la charla (ya en el hilo de la interfaz) ----------------

    def agregar(self, entrada: Entrada) -> None:
        self._quitar_bienvenida()
        if entrada.quien is Quien.ACCION:
            self._quitar_tarjeta()
        self._agregar_al_final(_widget_para(entrada))
        self._actualizar_titulo()

    def empezar_respuesta(self) -> None:
        self._mensaje_actual = MensajeDeCece()
        self._agregar_al_final(self._mensaje_actual)

    def escribir(self, fragmento: str) -> None:
        if self._mensaje_actual is not None:
            self._mensaje_actual.agregar(fragmento)

    def descartar_respuesta(self) -> None:
        """El programa le insistió al modelo: lo que venía escribiendo no vale."""
        mensaje, self._mensaje_actual = self._mensaje_actual, None
        if mensaje is not None and mensaje.get_parent() is not None:
            self._lista.remove(mensaje)
        self._mostrar_pensando(self.charla.estado is Estado.PENSANDO)

    def terminar_respuesta(self, entrada: Entrada) -> None:
        mensaje, self._mensaje_actual = self._mensaje_actual, None
        if mensaje is None:
            return
        if entrada.texto:
            mensaje.terminar(entrada.texto)
        else:
            self._lista.remove(mensaje)
        self._mostrar_pensando(self.charla.estado is Estado.PENSANDO)

    def pedir_confirmacion(self, pedido: PedidoConfirmacion) -> None:
        # La contraseña se escribe en la ventana: si estaba escondida o
        # minimizada (le hablaron sin mirarla), aparece.
        self.traer_al_frente()
        self._mostrar_pensando(False)
        if isinstance(self._tarjeta, TarjetaDeConfirmacion) and pedido.hubo_error:
            self._tarjeta.actualizar(pedido)
            return
        # Después de elegir de a cuántas autorizar, la contraseña va en otra.
        self._quitar_tarjeta()
        self._tarjeta = (
            TarjetaDeEleccion(pedido, self.charla.responder_confirmacion)
            if pedido.elegir
            else TarjetaDeConfirmacion(pedido, self.charla.responder_confirmacion)
        )
        self._agregar_al_final(self._tarjeta)
        # La tarjeta hay que verla sí o sí: se baja hasta ella aunque se hubiera
        # subido, una vez que GTK la ubicó (antes su lugar todavía es 0, arriba).
        self._siguiendo = True
        GLib.timeout_add(50, _una_vez(self._bajar_a_la_tarjeta))

    def _bajar_a_la_tarjeta(self) -> None:
        self._ir_al_final()
        if self._tarjeta is not None:
            self._tarjeta.enfocar()

    def cambiar_estado(self, estado: Estado) -> None:
        self._actualizar_estado(estado)

    # --- Internos ---------------------------------------------------------------

    def _actualizar_titulo(self) -> None:
        """La charla abierta en el título; en el subtítulo, el estado y si falta guardar."""
        self._titulo.set_title(self.charla.nombre or "Charla nueva")
        partes = [self.charla.estado.value]
        if self.charla.estado is Estado.LISTA and self._preparando:
            partes = ["Preparando el modelo…"]
        dictado = getattr(self, "dictado", None)
        if self.charla.estado is Estado.LISTA and dictado is not None and dictado.escuchando:
            partes = [f"Esperando «{PALABRA}»…" if dictado.dormida else "Escuchando…"]
        if self.charla.claude_activo:
            partes.append(f"Claude {self._config.claude.modelo.capitalize()}")
        else:
            partes.append(self._config.cerebro.modelo)
        if self.charla.sin_guardar and self.charla.entradas and not self.charla.autoguardado:
            partes.append("sin guardar")
        self._titulo.set_subtitle(" · ".join(partes))
        libre = not self.charla.ocupada
        for nombre in ("guardar",):
            accion = self.lookup_action(nombre)
            if accion is not None:
                accion.set_enabled(libre and bool(self.charla.entradas) and self.charla.sin_guardar)

    def _actualizar_estado(self, estado: Estado) -> None:
        ocupada = estado is not Estado.LISTA
        if not ocupada:
            # Con autoguardado, la charla se acaba de guardar: el panel lo muestra.
            self._refrescar_panel()
        self._actualizar_titulo()
        for nombre in ("nueva-charla", "abrir-charla", "borrar-charla", "dictar"):
            accion = self.lookup_action(nombre)
            if accion is not None:
                accion.set_enabled(not ocupada)
        # Con Cece ocupada no se dicta: lo dictado no tendría adónde ir, y con la
        # tarjeta de contraseña abierta la voz no puede confirmar nada.
        # Con la escucha continua prendida el micrófono sigue abierto, aunque
        # esté ocupada: es lo que permite cortarla hablándole encima.
        if (
            ocupada
            and getattr(self, "dictado", None)
            and self.dictado.escuchando
            and not self.dictado.continua
        ):
            self.dictado.detener()
        if ocupada:
            self._enviar.set_icon_name("media-playback-stop-symbolic")
            self._enviar.set_tooltip_text("Cortar (Esc)")
            self._enviar.remove_css_class("suggested-action")
            self._enviar.add_css_class("destructive-action")
        else:
            self._enviar.set_icon_name("go-up-symbolic")
            self._enviar.set_tooltip_text("Enviar (Enter) · Shift+Enter salta de línea")
            self._enviar.remove_css_class("destructive-action")
            self._enviar.add_css_class("suggested-action")
            self._quitar_tarjeta()
        self._mostrar_pensando(estado is Estado.PENSANDO and self._mensaje_actual is None)
        if not ocupada:
            self._texto.grab_focus()

    def _mostrar_pensando(self, si: bool) -> None:
        if self._pensando.get_parent() is not None:
            self._lista.remove(self._pensando)
        if si:
            self._agregar_al_final(self._pensando)

    def _agregar_al_final(self, widget: Gtk.Widget) -> None:
        # El indicador de «pensando» siempre queda último.
        if widget is not self._pensando and self._pensando.get_parent() is not None:
            self._lista.remove(self._pensando)
            self._lista.append(widget)
            self._lista.append(self._pensando)
        else:
            self._lista.append(widget)

    def _quitar_tarjeta(self) -> None:
        if self._tarjeta is not None:
            self._lista.remove(self._tarjeta)
            self._tarjeta = None

    def _quitar_bienvenida(self) -> None:
        if self._bienvenida is not None:
            self._lista.remove(self._bienvenida)
            self._bienvenida = None

    def _al_desplazar(self, ajuste: Gtk.Adjustment) -> None:
        if self._desplazando_yo:
            return
        fin = ajuste.get_upper() - ajuste.get_page_size()
        self._siguiendo = ajuste.get_value() >= fin - _PEGADO_AL_FINAL

    def _al_crecer(self, _ajuste: Gtk.Adjustment) -> None:
        if self._siguiendo:
            self._ir_al_final()
            # «changed» llega mientras GTK acomoda la charla, y ahí el cambio
            # de posición no mueve la vista hasta el próximo acomodo: con una
            # tarjeta que crece y queda quieta, los botones quedaban tapados
            # (29/09/2026). Otra vez, ya acomodada.
            GLib.idle_add(_una_vez(self._seguir_si_corresponde))

    def _seguir_si_corresponde(self) -> None:
        if self._siguiendo:
            self._ir_al_final()
            # El valor ya quedó puesto (en el aviso), así que no se vuelve a
            # avisar: sin esto, la vista no se movía.
            self._desplazable.get_child().queue_allocate()

    def _ir_al_final(self) -> None:
        ajuste = self._desplazable.get_vadjustment()
        self._desplazando_yo = True
        try:
            ajuste.set_value(ajuste.get_upper() - ajuste.get_page_size())
        finally:
            self._desplazando_yo = False

    def _precargar(self) -> None:
        error = self.charla.precargar()
        GLib.idle_add(self._precarga_terminada, error)

    def _precarga_terminada(self, error: str) -> bool:
        self._preparando = False
        if error:
            self.agregar(Entrada(Quien.AVISO, error))
        self._actualizar_estado(self.charla.estado)
        return False


def _widget_para(entrada: Entrada) -> Gtk.Widget:
    if entrada.quien is Quien.USUARIO:
        return MensajeDelUsuario(entrada)
    if entrada.quien is Quien.CECE:
        return MensajeDeCece(entrada)
    if entrada.quien is Quien.ACCION:
        return LineaDeAccion(entrada)
    return Aviso(entrada)


def _icono_y_texto(icono: str, texto: str) -> Gtk.Widget:
    caja = Gtk.Box(spacing=6)
    caja.append(Gtk.Image.new_from_icon_name(icono))
    caja.append(Gtk.Label(label=texto))
    return caja


def _una_vez(funcion: Callable[[], None]) -> Callable[[], bool]:
    """Para `GLib.idle_add`, que repite mientras la función devuelva True."""

    def correr() -> bool:
        funcion()
        return False

    return correr


def _nubes() -> list[Nube]:
    """Las nubes que Cece sabe usar (core/herramientas/nube.py). Cada pedido
    pregunta cuáles están conectadas: se conectan desde Preferencias."""
    from ce_ce.sysint.google_drive import GoogleDrive
    from ce_ce.sysint.onedrive import OneDrive

    return [OneDrive(), GoogleDrive()]


def _menu_principal() -> Gio.Menu:
    menu = Gio.Menu()
    tema = Gio.MenuItem()
    tema.set_attribute_value("custom", GLib.Variant.new_string("tema"))
    arriba = Gio.Menu()
    arriba.append_item(tema)
    menu.append_section(None, arriba)
    menu.append("Nueva charla", "win.nueva-charla")
    menu.append("Guardar la charla", "win.guardar")
    menu.append("Charlas guardadas", "win.mostrar-charlas")
    menu.append("Preferencias", "win.preferencias")
    menu.append(f"Acerca de {APP_TITULO}", "app.acerca-de")
    menu.append("Salir", "app.salir")
    return menu


class _OyenteGtk:
    """Lleva cada aviso de la charla al hilo de la interfaz, en orden."""

    def __init__(self, ventana: VentanaDeCharla) -> None:
        self._ventana = ventana

    @property
    def _voz(self):
        # A la voz se le avisa en el hilo de la charla, sin pasar por la
        # interfaz: encolar una frase no toca widgets y así suena antes.
        return self._ventana.voz.voz

    def _en_la_interfaz(self, funcion: Callable[..., None], *argumentos: object) -> None:
        def correr() -> bool:
            funcion(*argumentos)
            return False

        GLib.idle_add(correr)

    def al_agregar(self, entrada: Entrada) -> None:
        self._en_la_interfaz(self._ventana.agregar, entrada)

    def al_empezar_respuesta(self) -> None:
        self._voz.al_empezar_respuesta()
        self._en_la_interfaz(self._ventana.empezar_respuesta)

    def al_escribir(self, fragmento: str) -> None:
        self._voz.al_escribir(fragmento)
        self._en_la_interfaz(self._ventana.escribir, fragmento)

    def al_terminar_respuesta(self, entrada: Entrada) -> None:
        self._voz.al_terminar_respuesta(entrada)
        self._en_la_interfaz(self._ventana.terminar_respuesta, entrada)

    def al_descartar_respuesta(self) -> None:
        self._voz.al_descartar_respuesta()
        self._en_la_interfaz(self._ventana.descartar_respuesta)

    def al_pedir_confirmacion(self, pedido: PedidoConfirmacion) -> None:
        self._voz.al_pedir_confirmacion(pedido)
        self._en_la_interfaz(self._ventana.pedir_confirmacion, pedido)

    def al_cambiar_estado(self, estado: Estado) -> None:
        if estado is Estado.LISTA:
            self._voz.terminar_turno()
        self._en_la_interfaz(self._ventana.cambiar_estado, estado)
