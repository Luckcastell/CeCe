"""Oscuro, claro o el del sistema: los colores de la ventana de Cece (25/09/2026).

Sólo los de Cece. El del escritorio entero lo cambia la herramienta
`modo_oscuro` con `de="computadora"` (`sysint/equipo.py`, por gsettings).
Los estilos propios (`ui/estilo.py`) usan las variables de libadwaita, así
que se adaptan solos.
"""

from __future__ import annotations

import gi

gi.require_version("Adw", "1")
from gi.repository import Adw  # noqa: E402

# Mismo orden que `config.TEMAS`: así se muestran.
ETIQUETAS = {"sistema": "Del sistema", "claro": "Claro", "oscuro": "Oscuro"}
ICONOS = {
    "sistema": "computer-symbolic",
    "claro": "weather-clear-symbolic",
    "oscuro": "weather-clear-night-symbolic",
}
_ESQUEMAS = {
    # DEFAULT sigue a GNOME en vivo: si el escritorio cambia, Cece también.
    "sistema": Adw.ColorScheme.DEFAULT,
    "claro": Adw.ColorScheme.FORCE_LIGHT,
    "oscuro": Adw.ColorScheme.FORCE_DARK,
}


def aplicar(tema: str) -> None:
    Adw.StyleManager.get_default().set_color_scheme(_ESQUEMAS.get(tema, Adw.ColorScheme.DEFAULT))


def selector(elegido: str, con_texto: bool = False) -> Adw.ToggleGroup:
    """Los tres botones: con ícono en el menú, con texto en Preferencias."""
    grupo = Adw.ToggleGroup(valign=3)  # Gtk.Align.CENTER
    for nombre, etiqueta in ETIQUETAS.items():
        if con_texto:
            grupo.add(Adw.Toggle(name=nombre, label=etiqueta))
        else:
            grupo.add(Adw.Toggle(name=nombre, icon_name=ICONOS[nombre], tooltip=etiqueta))
    grupo.set_active_name(elegido)
    return grupo
