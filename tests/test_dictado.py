"""El dictado sin micrófono: cómo se arma la captura."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from ce_ce.core.audio.devices import AudioDevice, DeviceKind
from ce_ce.core.dictation.capture import MicrophoneStream


def test_sin_microfono_elegido_captura_del_predeterminado() -> None:
    descripcion = MicrophoneStream(
        AudioDevice("", "", "", DeviceKind.MICROPHONE)
    ).build_description()
    assert descripcion.startswith("pipewiresrc !") and "target-object" not in descripcion


def test_con_microfono_elegido_captura_de_ese() -> None:
    microfono = AudioDevice("alsa_input.x", "alsa_input.x", "Mic", DeviceKind.MICROPHONE)
    assert "target-object=alsa_input.x" in MicrophoneStream(microfono).build_description()


# --- Llamarla por su nombre con la escucha continua (25/09/2026) --------------------


class _Reloj:
    """Hace de GLib: guarda las esperas en vez de programarlas."""

    def __init__(self) -> None:
        self.esperas: dict[int, tuple[int, Any]] = {}
        self._siguiente = 0

    def timeout_add_seconds(self, segundos: int, funcion: Any) -> int:
        self._siguiente += 1
        self.esperas[self._siguiente] = (segundos, funcion)
        return self._siguiente

    def source_remove(self, fuente: int) -> None:
        self.esperas.pop(fuente)

    def vencer(self) -> None:
        for _segundos, funcion in list(self.esperas.values()):
            funcion()
        self.esperas.clear()


def _dictado(monkeypatch: pytest.MonkeyPatch) -> tuple[Any, _Reloj, list[str]]:
    from ce_ce.ui import dictado

    reloj = _Reloj()
    monkeypatch.setattr(dictado, "GLib", reloj)
    eventos: list[str] = []
    control = dictado.ControlDeDictado.__new__(dictado.ControlDeDictado)
    from ce_ce.core.config import Config

    control._config = Config()
    control.continua = True
    control._esperando_el_pedido = False
    control._espera = 0
    control._al_texto = lambda texto: eventos.append(f"pedido: {texto}")
    control._al_cambiar = lambda: None
    control._al_oir_una_voz = lambda: None
    control._al_despertar = lambda: eventos.append("despierta")
    control._al_no_pidieron_nada = lambda: eventos.append("nada")
    return control, reloj, eventos


def test_llamada_con_un_pedido_despierta_y_lo_manda(monkeypatch: pytest.MonkeyPatch) -> None:
    control, reloj, eventos = _dictado(monkeypatch)
    control._frase(SimpleNamespace(text="Cece, hola"))
    assert eventos == ["despierta", "pedido: hola"]
    assert not reloj.esperas


def test_llamada_sola_espera_unos_segundos_y_vuelve_a_dormir(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    control, reloj, eventos = _dictado(monkeypatch)
    control._frase(SimpleNamespace(text="Cece."))
    assert eventos == ["despierta"] and not control.dormida
    assert [s for s, _f in reloj.esperas.values()] == [6]
    reloj.vencer()
    assert eventos == ["despierta", "nada"] and control.dormida


def test_llamada_sola_y_despues_el_pedido(monkeypatch: pytest.MonkeyPatch) -> None:
    control, reloj, eventos = _dictado(monkeypatch)
    control._frase(SimpleNamespace(text="Cece"))
    control._empezaron_a_hablar()  # le da tiempo a terminar la frase
    assert [s for s, _f in reloj.esperas.values()] == [20]
    control._frase(SimpleNamespace(text="¿qué hora es?"))
    assert eventos == ["despierta", "pedido: ¿qué hora es?"]
    assert not reloj.esperas  # ya no se cierra sola
