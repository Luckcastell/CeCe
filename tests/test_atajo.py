"""El atajo Super+C de GNOME, contra un dconf de mentira: no toca el escritorio real."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

# Cada prueba corre en un proceso aparte con el backend de memoria de GSettings:
# así no se escribe en el dconf de verdad aunque algo falle.
PROGRAMA = """
from gi.repository import Gio
from ce_ce.sysint import atajo_gnome as a
base = Gio.Settings.new(a._ESQUEMA)
base.set_strv("custom-keybindings", ["/otro/"])
a.instalar("/ruta/ce-ce --dictar")
a.instalar("/ruta/ce-ce --dictar")  # dos veces: no se duplica
print(base.get_strv("custom-keybindings"))
atajo = Gio.Settings.new_with_path(a._ESQUEMA_ATAJO, a.RUTA)
print(atajo.get_string("binding"), atajo.get_string("command"), a.instalado())
a.quitar()
print(base.get_strv("custom-keybindings"), a.instalado())
"""


def test_instalar_y_quitar_no_toca_los_otros_atajos() -> None:
    entorno = dict(os.environ, GSETTINGS_BACKEND="memory")
    salida = subprocess.run(
        [sys.executable, "-c", PROGRAMA], capture_output=True, text=True, env=entorno
    )
    if "Este escritorio no es GNOME" in salida.stderr:
        pytest.skip("sin los esquemas de GNOME")
    lineas = salida.stdout.strip().splitlines()
    assert salida.returncode == 0, salida.stderr
    assert (
        lineas[0]
        == "['/otro/', '/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/ce-ce/']"
    )
    assert lineas[1] == "<Super>c /ruta/ce-ce --dictar True"
    assert lineas[2] == "['/otro/'] False"
