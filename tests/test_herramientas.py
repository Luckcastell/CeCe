"""Las herramientas de archivos, contra una carpeta personal de mentira."""

from __future__ import annotations

from pathlib import Path

import pytest

from ce_ce.core.herramientas import sistema


@pytest.fixture
def casa(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "Descargas").mkdir()
    return tmp_path


def crear(ruta: str, contenido: str = "hola que tal.") -> str:
    return sistema.CREAR_ARCHIVO.ejecutar(ruta=ruta, contenido=contenido)


def test_crea_con_ruta_relativa_a_la_casa(casa: Path) -> None:
    assert "Creé" in crear("Descargas/Pruebas1.txt")
    assert (casa / "Descargas" / "Pruebas1.txt").read_text() == "hola que tal."


def test_crea_con_tilde(casa: Path) -> None:
    crear("~/Descargas/a.txt")
    assert (casa / "Descargas" / "a.txt").exists()


def test_nunca_sobrescribe(casa: Path) -> None:
    archivo = casa / "Descargas" / "a.txt"
    archivo.write_text("original")
    assert "no lo sobrescribo" in crear("Descargas/a.txt", "pisado")
    assert archivo.read_text() == "original"


@pytest.mark.parametrize("ruta", ["/tmp/afuera.txt", "../afuera.txt", "Descargas/../../afuera.txt"])
def test_no_crea_fuera_de_la_casa(casa: Path, ruta: str) -> None:
    assert "No lo creé" in crear(ruta)
    assert not (casa.parent / "afuera.txt").exists()


@pytest.mark.parametrize("ruta", [".config/autostart/x.desktop", ".bashrc2", "Descargas/.oculto"])
def test_no_crea_nada_oculto(casa: Path, ruta: str) -> None:
    (casa / ".config" / "autostart").mkdir(parents=True)
    assert "ocultos" in crear(ruta)
    assert not (casa / ruta).exists()


def test_no_crea_carpetas_que_faltan(casa: Path) -> None:
    assert "No existe la carpeta" in crear("NoExiste/a.txt")


def test_leer_lo_creado(casa: Path) -> None:
    crear("Descargas/a.txt", "hola que tal.")
    assert "hola que tal." in sistema.LEER_ARCHIVO.ejecutar(ruta="Descargas/a.txt")


def test_leer_no_toca_lo_oculto(casa: Path) -> None:
    (casa / ".ssh").mkdir()
    (casa / ".ssh" / "id_ed25519").write_text("secreto")
    resultado = sistema.LEER_ARCHIVO.ejecutar(ruta=".ssh/id_ed25519")
    assert "secreto" not in resultado and "ocultos" in resultado


def test_leer_un_binario_no_devuelve_basura(casa: Path) -> None:
    (casa / "Descargas" / "foto.jpg").write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF")
    assert "no es un archivo de texto" in sistema.LEER_ARCHIVO.ejecutar(ruta="Descargas/foto.jpg")


def test_crear_y_leer_no_piden_contrasena_pero_borrar_si() -> None:
    assert not sistema.CREAR_ARCHIVO.destructiva
    assert not sistema.LEER_ARCHIVO.destructiva
    assert sistema.MOVER_A_PAPELERA.destructiva


def test_la_papelera_responde_a_borrar_y_eliminar() -> None:
    descripcion = sistema.MOVER_A_PAPELERA.descripcion
    assert "borrar" in descripcion and "eliminar" in descripcion


def test_la_accion_de_crear_muestra_lo_que_se_escribio(casa: Path) -> None:
    accion = sistema.CREAR_ARCHIVO.describir_accion(
        {"ruta": "Descargas/a.txt", "contenido": "holas que tal"}
    )
    assert "«holas que tal»" in accion
    largo = sistema.CREAR_ARCHIVO.describir_accion({"ruta": "a.txt", "contenido": "x" * 500})
    assert len(largo) < 200
