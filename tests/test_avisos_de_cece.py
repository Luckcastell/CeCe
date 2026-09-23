"""Lo que Cece dice por su cuenta: recordatorios y batería (Fase 6)."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from ce_ce.core.avisos import VigiaDeBateria, texto_del_recordatorio
from ce_ce.core.memoria import Recordatorio
from ce_ce.core.voz import VozDeCece
from ce_ce.sysint import autoarranque
from ce_ce.sysint.energia import nivel_de_bateria

AHORA = datetime(2026, 9, 22, 17, 30)


def test_un_recordatorio_a_tiempo_se_dice_sin_vueltas() -> None:
    recordatorio = Recordatorio(1, "Llamar a mamá", AHORA - timedelta(seconds=20))
    assert texto_del_recordatorio(recordatorio, AHORA) == "Te recuerdo: Llamar a mamá"


def test_uno_que_se_paso_con_ce_ce_cerrada_lo_dice() -> None:
    recordatorio = Recordatorio(1, "Llamar a mamá", AHORA - timedelta(hours=2))
    texto = texto_del_recordatorio(recordatorio, AHORA)
    assert texto.startswith("Se pasó un recordatorio") and "15:30" in texto


def test_la_bateria_avisa_una_vez_por_bajada() -> None:
    vigia = VigiaDeBateria(15)
    assert vigia.revisar(True, 40) is None
    assert "15 %" in (vigia.revisar(True, 15) or "")
    assert vigia.revisar(True, 14) is None  # ya avisó
    assert "ya" in (vigia.revisar(True, 5) or "")  # crítica: otro aviso
    assert vigia.revisar(True, 4) is None
    # Enchufada y vuelta a desenchufar: la próxima bajada avisa de nuevo.
    assert vigia.revisar(False, 4) is None
    assert vigia.revisar(True, 12) is not None


def test_un_nivel_que_baila_en_el_umbral_no_avisa_a_cada_rato() -> None:
    vigia = VigiaDeBateria(15)
    assert vigia.revisar(True, 15) is not None
    assert vigia.revisar(True, 16) is None
    assert vigia.revisar(True, 15) is None


@pytest.mark.parametrize("nivel", [None, 3])
def test_en_cero_o_sin_bateria_no_avisa(nivel: int | None) -> None:
    assert VigiaDeBateria(0).revisar(True, nivel) is None
    assert VigiaDeBateria(15).revisar(True, None) is None


def test_el_nivel_sale_de_la_bateria_y_no_de_otra_fuente(tmp_path: Path) -> None:
    for nombre, tipo, capacidad in (("AC", "Mains", ""), ("BAT0", "Battery", "73")):
        (tmp_path / nombre).mkdir()
        (tmp_path / nombre / "type").write_text(f"{tipo}\n")
        if capacidad:
            (tmp_path / nombre / "capacity").write_text(f"{capacidad}\n")
    assert nivel_de_bateria(tmp_path) == 73
    assert nivel_de_bateria(tmp_path / "no-existe") is None


class Lector:
    def __init__(self) -> None:
        self.dicho: list[str] = []

    @property
    def esta_leyendo(self) -> bool:
        return False

    def encolar(self, texto: str) -> None:
        self.dicho.append(texto)

    def callar(self) -> None:
        pass


def test_la_voz_avisa_por_su_cuenta_pero_respeta_callar() -> None:
    lector = Lector()
    VozDeCece(lector).avisar("Te recuerdo: llamar a mamá")
    assert lector.dicho == ["Te recuerdo: llamar a mamá"]
    muda = Lector()
    VozDeCece(muda, activa=False).avisar("Te recuerdo: llamar a mamá")
    sin_salida = Lector()
    VozDeCece(sin_salida, salida_disponible=lambda: False).avisar("hola")
    assert muda.dicho == [] and sin_salida.dicho == []


def test_el_arranque_con_la_sesion_va_y_viene(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert not autoarranque.instalado()
    autoarranque.instalar("/ruta/a/ce-ce")
    texto = autoarranque.ruta().read_text()
    assert autoarranque.ruta().parent == tmp_path / "autostart"
    assert "Exec=/ruta/a/ce-ce --segundo-plano" in texto
    autoarranque.quitar()
    assert not autoarranque.instalado()
