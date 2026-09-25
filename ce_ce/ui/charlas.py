"""El panel de charlas guardadas y los diálogos para guardar, renombrar y borrar.

Pocas charlas, una por trabajo: el panel es una lista simple, con la abierta
marcada, un menú por charla y el interruptor del autoguardado al pie.
"""

from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from ce_ce.core.historial import CharlaGuardada  # noqa: E402
from ce_ce.ui.barras import sin_maximizar_con_doble_clic  # noqa: E402


class PanelDeCharlas(Gtk.Box):
    """Una caja con una `Adw.ToolbarView` adentro: esa clase no se puede heredar."""

    def __init__(self, al_cambiar_autoguardado: Callable[[bool], None]) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        vista = Adw.ToolbarView(vexpand=True)
        self.append(vista)
        cabecera = Adw.HeaderBar(show_end_title_buttons=False)
        cabecera.set_title_widget(Adw.WindowTitle(title="Charlas guardadas"))
        vista.add_top_bar(cabecera)
        sin_maximizar_con_doble_clic(cabecera)

        self._lista = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self._lista.add_css_class("navigation-sidebar")
        self._lista.connect("row-activated", self._al_activar)
        self._vacio = Gtk.Label(
            label="Todavía no guardaste ninguna charla.\nCon Ctrl+S se guarda la actual.",
            justify=Gtk.Justification.CENTER,
            wrap=True,
            margin_top=24,
            margin_start=12,
            margin_end=12,
        )
        self._vacio.add_css_class("dim-label")
        self._lista.set_placeholder(self._vacio)
        vista.set_content(Gtk.ScrolledWindow(child=self._lista, vexpand=True))

        self.interruptor = Adw.SwitchRow(
            title="Autoguardado",
            subtitle="Guardar sola la charla después de cada respuesta",
        )
        self.interruptor.connect(
            "notify::active", lambda fila, _p: al_cambiar_autoguardado(fila.get_active())
        )
        pie = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, margin_start=8, margin_end=8)
        pie.set_margin_bottom(8)
        pie.add_css_class("boxed-list")
        pie.append(self.interruptor)
        vista.add_bottom_bar(pie)
        sin_maximizar_con_doble_clic(pie)

    def mostrar(self, charlas: list[CharlaGuardada], abierta: int | None) -> None:
        while (fila := self._lista.get_row_at_index(0)) is not None:
            self._lista.remove(fila)
        for charla in charlas:
            fila = _FilaDeCharla(charla)
            self._lista.append(fila)
            if charla.id == abierta:
                self._lista.select_row(fila)

    def filas(self) -> list[_FilaDeCharla]:
        """Para las pruebas."""
        resultado = []
        indice = 0
        while (fila := self._lista.get_row_at_index(indice)) is not None:
            resultado.append(fila)
            indice += 1
        return resultado

    def _al_activar(self, _lista: Gtk.ListBox, fila: _FilaDeCharla) -> None:
        self.activate_action("win.abrir-charla", GLib.Variant.new_int64(fila.charla.id))


class _FilaDeCharla(Adw.ActionRow):
    def __init__(self, charla: CharlaGuardada) -> None:
        # Sin markup: un nombre con «&» o «<» no puede romper la fila.
        super().__init__(title=charla.nombre, use_markup=False, activatable=True)
        self.charla = charla
        self.set_subtitle(f"{charla.actualizada:%d/%m %H:%M}")
        menu = Gio.Menu()
        objetivo = GLib.Variant.new_int64(charla.id)
        for texto, accion in (
            ("Renombrar…", "win.renombrar-charla"),
            ("Borrar…", "win.borrar-charla"),
        ):
            item = Gio.MenuItem.new(texto, None)
            item.set_action_and_target_value(accion, objetivo)
            menu.append_item(item)
        boton = Gtk.MenuButton(
            icon_name="view-more-symbolic",
            menu_model=menu,
            valign=Gtk.Align.CENTER,
            tooltip_text="Más opciones",
        )
        boton.add_css_class("flat")
        self.add_suffix(boton)


# --- Diálogos -----------------------------------------------------------------------
# Lo que se decide en un diálogo se hace un instante después de la respuesta,
# con el diálogo ya cerrado: con un diálogo abierto la ventana no atiende el
# pedido de cierre. Y no se puede esperar a «closed»: con un clic de verdad,
# libadwaita avisa «closed» ANTES que «response», así que al cerrarse todavía no
# se sabe qué se tocó (y ningún botón hacía nada, aunque la prueba pasaba).


def _al_cerrarse(dialogo: Adw.AlertDialog, hacer: Callable[[str], None]) -> None:
    def despues(respuesta: str) -> bool:
        hacer(respuesta)
        return False

    dialogo.connect("response", lambda _d, respuesta: GLib.idle_add(despues, respuesta))


def preguntar_si_guardar(
    padre: Gtk.Widget, motivo: str, al_decidir: Callable[[str], None]
) -> Adw.AlertDialog:
    """Guardar, No guardar o Cancelar. `al_decidir` recibe «guardar», «descartar» o «cancelar»."""
    dialogo = Adw.AlertDialog(
        heading="¿Guardar la charla?",
        body=f"Tiene cambios sin guardar. Si {motivo} sin guardar, se pierden.",
    )
    dialogo.add_response("cancelar", "Cancelar")
    dialogo.add_response("descartar", "No guardar")
    dialogo.add_response("guardar", "Guardar")
    dialogo.set_response_appearance("descartar", Adw.ResponseAppearance.DESTRUCTIVE)
    dialogo.set_response_appearance("guardar", Adw.ResponseAppearance.SUGGESTED)
    dialogo.set_default_response("guardar")
    dialogo.set_close_response("cancelar")
    _al_cerrarse(dialogo, al_decidir)
    dialogo.present(padre)
    return dialogo


def pedir_nombre(
    padre: Gtk.Widget,
    titulo: str,
    nombre: str,
    boton: str,
    al_aceptar: Callable[[str], None],
    al_cancelar: Callable[[], None] | None = None,
) -> Adw.AlertDialog:
    dialogo = Adw.AlertDialog(heading=titulo)
    entrada = Gtk.Entry(text=nombre, activates_default=True)
    dialogo.set_extra_child(entrada)
    dialogo.add_response("cancelar", "Cancelar")
    dialogo.add_response("aceptar", boton)
    dialogo.set_response_appearance("aceptar", Adw.ResponseAppearance.SUGGESTED)
    dialogo.set_default_response("aceptar")
    dialogo.set_close_response("cancelar")
    # No se acepta un nombre vacío.
    entrada.connect(
        "changed",
        lambda e: dialogo.set_response_enabled("aceptar", bool(e.get_text().strip())),
    )

    def al_responder(respuesta: str) -> None:
        if respuesta == "aceptar" and entrada.get_text().strip():
            al_aceptar(entrada.get_text().strip())
        elif al_cancelar is not None:
            al_cancelar()

    _al_cerrarse(dialogo, al_responder)
    dialogo.present(padre)
    entrada.grab_focus()
    entrada.select_region(0, -1)
    dialogo.entrada = entrada  # para las pruebas
    return dialogo


def confirmar_borrado(
    padre: Gtk.Widget, nombre: str, al_confirmar: Callable[[], None]
) -> Adw.AlertDialog:
    dialogo = Adw.AlertDialog(
        heading="¿Borrar la charla?",
        body=f"«{nombre}» se borra para siempre, con lo que Cece recordaba de ella.",
    )
    dialogo.add_response("cancelar", "Cancelar")
    dialogo.add_response("borrar", "Borrar")
    dialogo.set_response_appearance("borrar", Adw.ResponseAppearance.DESTRUCTIVE)
    dialogo.set_close_response("cancelar")
    _al_cerrarse(dialogo, lambda r: al_confirmar() if r == "borrar" else None)
    dialogo.present(padre)
    return dialogo
