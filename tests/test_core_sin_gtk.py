"""La regla central de la arquitectura: el core no importa GTK (PLAN.md §5).

Escrito como test para que romperla falle ruidosamente en vez de degradarse en
silencio hasta que algo del core deje de poder ejecutarse sin pantalla.
"""

from __future__ import annotations

import ast
import pkgutil
from pathlib import Path

import ce_ce.core

# Lo que no puede entrar al core son los toolkits de interfaz. GStreamer sí,
# aunque llegue por `gi`: reproducir un audio no necesita pantalla, y el core de
# Cece Personalizada —de donde vendrán los de voz— ya lo usa así.
PROHIBIDOS = {"PySide6", "PyQt5", "PyQt6", "shiboken6"}
WIDGETS_DE_GI = {"Gtk", "Gdk", "Adw", "Vte", "Pango", "GdkPixbuf"}


def _modulos() -> list[Path]:
    raiz = Path(ce_ce.core.__file__).parent
    archivos = [Path(raiz, "__init__.py")]
    for info in pkgutil.walk_packages([str(raiz)], prefix=""):
        modulo = Path(raiz, *info.name.split("."))
        archivos.append(modulo / "__init__.py" if info.ispkg else modulo.with_suffix(".py"))
    return [ruta for ruta in archivos if ruta.exists()]


def test_hay_modulos_que_revisar() -> None:
    """Si la recolección diera vacío, el test de abajo pasaría sin mirar nada."""
    assert len(_modulos()) > 5


def test_el_core_no_importa_widgets() -> None:
    ofensores: list[str] = []
    for ruta in _modulos():
        arbol = ast.parse(ruta.read_text(encoding="utf-8"), filename=str(ruta))
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.Import):
                nombres = [alias.name for alias in nodo.names]
            elif isinstance(nodo, ast.ImportFrom):
                nombres = [nodo.module or ""]
            else:
                continue
            for nombre in nombres:
                if nombre.split(".")[0] in PROHIBIDOS:
                    ofensores.append(f"{ruta.name}:{nodo.lineno} importa {nombre}")

            if isinstance(nodo, ast.ImportFrom) and nodo.module == "gi.repository":
                for alias in nodo.names:
                    if alias.name in WIDGETS_DE_GI:
                        ofensores.append(f"{ruta.name}:{nodo.lineno} importa {alias.name}")

    assert not ofensores, "El core debe poder usarse sin interfaz gráfica:\n" + "\n".join(ofensores)
