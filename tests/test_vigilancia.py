"""«Avisame cuando termine»: programas y descargas (Fase 6)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from ce_ce.core.herramientas.vigilar import herramientas_de_vigilancia
from ce_ce.core.vigilancia import Vigilancias
from ce_ce.sysint import procesos


def _herramienta(vigilancias: Vigilancias, **dobles: object):  # type: ignore[no-untyped-def]
    (herramienta,) = herramientas_de_vigilancia(vigilancias, **dobles)  # type: ignore[arg-type]
    return herramienta


def test_espera_a_que_terminen_todos_los_procesos() -> None:
    vivos = {10, 11}
    vigilancias = Vigilancias()
    herramienta = _herramienta(
        vigilancias,
        buscar=lambda _n: [procesos.Proceso(10, "apt"), procesos.Proceso(11, "apt")],
        existe=lambda pid: pid in vivos,
    )
    assert "apt (2 procesos)" in herramienta.ejecutar(que="apt")
    vivos.discard(10)
    assert vigilancias.terminadas() == []
    vivos.clear()
    assert vigilancias.terminadas() == ["apt"]
    assert vigilancias.pendientes() == []  # avisa una sola vez


def test_un_programa_que_no_corre_se_le_dice_al_modelo() -> None:
    vigilancias = Vigilancias()
    herramienta = _herramienta(vigilancias, buscar=lambda _n: [])
    assert "No encontré" in herramienta.ejecutar(que="compilacion")
    assert vigilancias.pendientes() == []


def test_las_descargas_terminan_cuando_desaparece_el_archivo_a_medias() -> None:
    bajando = ["ubuntu.iso"]
    vigilancias = Vigilancias()
    herramienta = _herramienta(vigilancias, descargas=lambda: list(bajando))
    assert "ubuntu.iso" in herramienta.ejecutar(que="la descarga")
    assert vigilancias.terminadas() == []
    bajando.clear()
    assert vigilancias.terminadas() == ["la descarga de ubuntu.iso"]


def test_sin_descargas_en_curso_lo_dice(tmp_path: Path) -> None:
    herramienta = _herramienta(Vigilancias(), descargas=lambda: [], carpeta=lambda: tmp_path)
    assert "No hay ninguna descarga" in herramienta.ejecutar(que="descarga")


def test_encuentra_un_proceso_de_verdad_y_no_a_si_mismo() -> None:
    hijo = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        encontrados = procesos.buscar(Path(sys.executable).name)
        pids = {p.pid for p in encontrados}
        assert hijo.pid in pids and os.getpid() not in pids
        assert procesos.existe(hijo.pid)
    finally:
        hijo.kill()
        hijo.wait()
    assert not procesos.existe(hijo.pid)


def test_los_archivos_a_medias_de_firefox_y_chrome(tmp_path: Path) -> None:
    for nombre in ("ubuntu.iso.part", "foto.jpg.crdownload", "listo.pdf"):
        (tmp_path / nombre).write_text("")
    assert procesos.descargas_a_medias(tmp_path) == ["foto.jpg", "ubuntu.iso"]
