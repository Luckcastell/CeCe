"""La instalación nativa, sin instalar nada de verdad (Fase 7)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from ce_ce import APP_ID
from ce_ce.sysint import instalacion


@pytest.fixture
def casa(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / ".local/share"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    return tmp_path


def _git(repo: Path, *argumentos: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *argumentos],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _repo_con_commits(carpeta: Path) -> Path:
    carpeta.mkdir()
    _git(carpeta, "init", "-q")
    (carpeta / "a.txt").write_text("1")
    _git(carpeta, "add", ".")
    _git(carpeta, "commit", "-qm", "Primera versión")
    return carpeta


def _marcar_instalada(repo: Path, commit: str) -> None:
    instalacion.carpeta().mkdir(parents=True)
    (instalacion.carpeta() / "instalado.json").write_text(
        json.dumps({"version": "0.1.0", "commit": commit, "repositorio": str(repo), "fecha": "hoy"})
    )


def test_el_icono_viaja_con_el_codigo() -> None:
    assert instalacion.icono_del_paquete().is_file()
    assert instalacion.icono_del_paquete().name == f"{APP_ID}.svg"


def test_la_entrada_del_menu_usa_el_comando_y_el_icono() -> None:
    texto = instalacion.contenido_del_escritorio("/home/x/.local/bin/ce-ce")
    assert "Exec=/home/x/.local/bin/ce-ce\n" in texto and f"Icon={APP_ID}\n" in texto


def test_sin_instalar_no_hay_version_nueva_ni_comando(casa: Path) -> None:
    assert instalacion.instalada() is None
    assert instalacion.version_nueva() is None
    assert instalacion.comando_instalado() is None


def test_avisa_cuando_el_repositorio_tiene_commits_nuevos(casa: Path) -> None:
    repo = _repo_con_commits(casa / "repo")
    _marcar_instalada(repo, _git(repo, "rev-parse", "HEAD"))
    assert instalacion.version_nueva() is None
    (repo / "a.txt").write_text("2")
    assert instalacion.version_nueva() is None  # sin confirmar no es una versión
    _git(repo, "commit", "-qam", "Recordatorios de segundos")
    assert instalacion.version_nueva() == "1 cambio; el último: «Recordatorios de segundos»"


def test_otra_rama_no_es_una_version_nueva(casa: Path) -> None:
    repo = _repo_con_commits(casa / "repo")
    base = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-qb", "prueba")
    (repo / "a.txt").write_text("rama")
    _git(repo, "commit", "-qam", "En una rama")
    _marcar_instalada(repo, _git(repo, "rev-parse", "HEAD"))
    _git(repo, "checkout", "-q", base)
    assert instalacion.version_nueva() is None


def test_el_comando_instalado_es_el_enlace_a_la_instalacion(casa: Path) -> None:
    ejecutable = instalacion.carpeta() / "actual/venv/bin/ce-ce"
    ejecutable.parent.mkdir(parents=True)
    ejecutable.write_text("#!/bin/sh\n")
    instalacion.lanzador().parent.mkdir(parents=True)
    instalacion.lanzador().symlink_to(ejecutable)
    assert instalacion.comando_instalado() == str(instalacion.lanzador())


def test_otro_ce_ce_en_local_bin_no_se_toma_por_el_instalado(casa: Path) -> None:
    instalacion.lanzador().parent.mkdir(parents=True)
    instalacion.lanzador().write_text("#!/bin/sh\n")
    assert instalacion.comando_instalado() is None
    instalacion.desinstalar()
    assert instalacion.lanzador().exists()  # no era nuestro: no se borra


def test_desinstalar_no_borra_la_voz_si_no_se_pide(casa: Path) -> None:
    from ce_ce.core import paths

    voz = paths.voces_dir() / "es_AR-cece.onnx"
    voz.parent.mkdir(parents=True)
    voz.write_text("irrecuperable")
    paths.historial_db().write_text("charlas")
    instalacion.carpeta().mkdir(parents=True)
    instalacion.desinstalar(borrar_datos=True)
    assert voz.exists()
    assert not paths.historial_db().exists() and not instalacion.carpeta().exists()
    instalacion.desinstalar(borrar_voces=True)
    assert not voz.exists()
