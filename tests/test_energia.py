"""Cuándo se considera que la máquina anda a batería."""

from __future__ import annotations

from pathlib import Path

from ce_ce.sysint.energia import a_bateria


def fuente(carpeta: Path, nombre: str, **archivos: str) -> None:
    ruta = carpeta / nombre
    ruta.mkdir()
    for archivo, contenido in archivos.items():
        (ruta / archivo).write_text(f"{contenido}\n")


def test_enchufada_no_es_a_bateria_aunque_un_puerto_usb_diga_que_descarga(tmp_path: Path) -> None:
    """Lo que le pasó al usuario: un USB-C vacío dice «Discharging» para siempre."""
    fuente(tmp_path, "AC", type="Mains", online="1")
    fuente(tmp_path, "BAT0", type="Battery", status="Full")
    fuente(tmp_path, "ucsi-source-psy-USBC000:002", type="USB", status="Discharging", online="0")
    assert not a_bateria(tmp_path)


def test_desenchufada_es_a_bateria(tmp_path: Path) -> None:
    fuente(tmp_path, "AC", type="Mains", online="0")
    fuente(tmp_path, "BAT0", type="Battery", status="Discharging")
    assert a_bateria(tmp_path)


def test_una_computadora_de_escritorio_nunca_esta_a_bateria(tmp_path: Path) -> None:
    fuente(tmp_path, "AC", type="Mains", online="1")
    assert not a_bateria(tmp_path)


def test_sin_fuentes_de_energia_no_se_inventa_nada(tmp_path: Path) -> None:
    assert not a_bateria(tmp_path / "no-existe")
