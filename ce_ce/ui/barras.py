"""Que el doble clic en las barras no maximice la ventana (pedido del usuario, 25/09/2026).

En libadwaita, la barra de arriba y la de abajo de un `ToolbarView` son barras
de título, y también la cabecera de cada diálogo (Preferencias, «Acerca de»):
con doble clic, la ventana se maximiza o se restaura. Apagarlo con
`gtk-titlebar-double-click` no sirve en Wayland: GTK (4.10+) le pasa el gesto
a GNOME (`Gdk.Toplevel.titlebar_gesture`), que usa su propia configuración, la
de todas las ventanas. Así que se atrapa el segundo clic antes que el asa
(`Gtk.WindowHandle`), en la fase de captura, salvo sobre un botón o un campo.

Los asas no son sólo las barras: la hoja entera de cada diálogo está dentro
de una (`WindowHandle < AdwFloatingSheet`), así que el doble clic en cualquier
lugar vacío de Preferencias maximizaba. `atrapar_en_asas` pone el bloqueo en
el padre de cada asa de un widget; la ventana lo llama con cada diálogo que se
abre. (Un bloqueo en la ventana entera, que mirara si el clic caía en un asa,
no anduvo: el usuario lo vio seguir pasando.)

Y un segundo bloqueo, **después** de los campos: el de captura deja pasar el
doble clic sobre la caja de escribir (para seleccionar una palabra), y la
caja, vacía, no se lo queda: seguía hasta el asa y maximizaba. En la fase de
burbuja, en el hijo del asa, el doble clic ya pasó por la caja (que
seleccionó, si había qué) y se atrapa antes de llegar al asa. Sólo se deja
pasar sobre un botón, que necesita el segundo clic entero.
"""

from __future__ import annotations

from collections.abc import Iterator

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

NOMBRE = "sin-doble-clic"
NOMBRE_DESPUES = "sin-doble-clic-despues"
# Lo que sí tiene que recibir el doble clic.
_INTERACTIVOS = (
    Gtk.Button, Gtk.Editable, Gtk.Text, Gtk.TextView, Gtk.MenuButton, Gtk.ListBoxRow,
)  # fmt: skip


def sin_maximizar_con_doble_clic(barra: Gtk.Widget) -> None:
    if tiene_bloqueo(barra):
        return
    gesto = Gtk.GestureClick(button=0, name=NOMBRE)
    gesto.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    gesto.connect("pressed", _al_apretar, barra)
    barra.add_controller(gesto)


def atrapar_en_asas(raiz: Gtk.Widget) -> None:
    """Los dos bloqueos en cada asa (`Gtk.WindowHandle`) que haya adentro: antes,
    en su padre; después, en su hijo."""
    for widget in _descendientes(raiz):
        if not isinstance(widget, Gtk.WindowHandle):
            continue
        padre, hijo = widget.get_parent(), widget.get_child()
        if padre is not None:
            sin_maximizar_con_doble_clic(padre)
        if hijo is not None and not tiene_bloqueo(hijo, NOMBRE_DESPUES):
            gesto = Gtk.GestureClick(button=0, name=NOMBRE_DESPUES)
            gesto.set_propagation_phase(Gtk.PropagationPhase.BUBBLE)
            gesto.connect("pressed", _al_apretar_despues, hijo)
            hijo.add_controller(gesto)


def tiene_bloqueo(widget: Gtk.Widget, nombre: str = NOMBRE) -> bool:
    controles = widget.observe_controllers()
    return any(
        getattr(controles.get_item(i), "get_name", lambda: "")() == nombre
        for i in range(controles.get_n_items())
    )


def _al_apretar(gesto: Gtk.GestureClick, veces: int, x: float, y: float, barra: Gtk.Widget) -> None:
    if veces < 2:
        return
    tocado = barra.pick(x, y, Gtk.PickFlags.DEFAULT)
    while tocado is not None and tocado is not barra:
        if isinstance(tocado, _INTERACTIVOS):
            return
        tocado = tocado.get_parent()
    gesto.set_state(Gtk.EventSequenceState.CLAIMED)


def _al_apretar_despues(
    gesto: Gtk.GestureClick, veces: int, x: float, y: float, hijo: Gtk.Widget
) -> None:
    if veces < 2:
        return
    tocado = hijo.pick(x, y, Gtk.PickFlags.DEFAULT)
    while tocado is not None and tocado is not hijo:
        if isinstance(tocado, (Gtk.Button, Gtk.MenuButton)):
            return  # su clic se completa al soltar: no se le corta
        tocado = tocado.get_parent()
    gesto.set_state(Gtk.EventSequenceState.CLAIMED)


def _descendientes(widget: Gtk.Widget) -> Iterator[Gtk.Widget]:
    hijo = widget.get_first_child()
    while hijo is not None:
        yield hijo
        yield from _descendientes(hijo)
        hijo = hijo.get_next_sibling()
