"""La hoja de estilo de la ventana, con los colores de libadwaita.

Todo sale de las variables del tema (`--accent-bg-color`, `--card-bg-color`…):
así la ventana sigue el modo claro u oscuro y el color de acento del sistema
sin código propio.
"""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402

CSS = """
.burbuja {
    padding: 8px 12px;
    border-radius: 16px;
}
.burbuja-usuario {
    background: var(--accent-bg-color);
    color: var(--accent-fg-color);
    border-bottom-right-radius: 4px;
}
.burbuja-cece {
    background: var(--card-bg-color);
    color: var(--card-fg-color);
    border-bottom-left-radius: 4px;
    box-shadow: 0 1px 3px alpha(black, 0.12);
}
.meta {
    font-size: 0.85em;
    opacity: 0.65;
}
.accion {
    font-size: 0.9em;
    opacity: 0.8;
}
.accion-cancelada {
    color: var(--warning-color);
    opacity: 1;
}
.aviso {
    font-size: 0.9em;
    color: var(--error-color);
}
.anterior {
    opacity: 0.55;
}
.separador {
    font-size: 0.85em;
    opacity: 0.6;
}
.tarjeta-confirmacion {
    padding: 14px;
    border: 1px solid var(--warning-color);
}
.tarjeta-confirmacion .titulo {
    font-weight: bold;
    color: var(--warning-color);
}
.tarjeta-confirmacion .error {
    color: var(--error-color);
}
.caja-de-texto {
    border-radius: 12px;
    padding: 6px 8px;
    background: var(--view-bg-color);
}
/* Sin esto, la barra impone ~54 px de alto mínimo a la caja de texto. */
.caja-de-texto scrollbar,
.caja-de-texto scrollbar trough,
.caja-de-texto scrollbar slider {
    min-height: 0;
}
.caja-de-texto textview,
.caja-de-texto textview text {
    background: transparent;
}
"""


def aplicar() -> None:
    proveedor = Gtk.CssProvider()
    proveedor.load_from_string(CSS)
    pantalla = Gdk.Display.get_default()
    if pantalla is not None:
        Gtk.StyleContext.add_provider_for_display(
            pantalla, proveedor, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
