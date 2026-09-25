"""Que el doble clic en las barras no maximice la ventana (pedido del usuario, 25/09/2026).

En libadwaita, la barra de arriba y la de abajo de un `ToolbarView` son barras
de título: con doble clic, la ventana se maximiza o se restaura. Apagarlo con
`gtk-titlebar-double-click` no sirve en Wayland: GTK (4.10+) le pasa el gesto
a GNOME (`Gdk.Toplevel.titlebar_gesture`), que usa su propia configuración, la
de todas las ventanas. Así que la barra atrapa el segundo clic antes que su
asa, en la fase de captura, salvo sobre un botón o un campo de texto.
"""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

NOMBRE = "sin-doble-clic"
# Lo que sí tiene que recibir el doble clic.
_INTERACTIVOS = (
    Gtk.Button, Gtk.Editable, Gtk.Text, Gtk.TextView, Gtk.MenuButton, Gtk.ListBoxRow,
)  # fmt: skip


def sin_maximizar_con_doble_clic(barra: Gtk.Widget) -> None:
    gesto = Gtk.GestureClick(button=0, name=NOMBRE)
    gesto.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    gesto.connect("pressed", _al_apretar, barra)
    barra.add_controller(gesto)


def _al_apretar(gesto: Gtk.GestureClick, veces: int, x: float, y: float, barra: Gtk.Widget) -> None:
    if veces < 2:
        return
    tocado = barra.pick(x, y, Gtk.PickFlags.DEFAULT)
    while tocado is not None and tocado is not barra:
        if isinstance(tocado, _INTERACTIVOS):
            return
        tocado = tocado.get_parent()
    gesto.set_state(Gtk.EventSequenceState.CLAIMED)
