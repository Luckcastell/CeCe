"""La lectura de la contraseña: sólo dígitos, visibles como «•», y aviso de Bloq Num."""

from __future__ import annotations

from ce_ce.sysint.secreto import MARCA, LectorDeSecreto


def teclear(teclas: str) -> tuple[LectorDeSecreto, str]:
    lector = LectorDeSecreto()
    pantalla = ""
    for tecla in teclas:
        pantalla += lector.tecla(tecla)
        if lector.lectura.terminada:
            break
    return lector, pantalla


def test_los_digitos_se_ven_como_puntos_y_nunca_en_claro() -> None:
    lector, pantalla = teclear("2020\r")
    assert lector.lectura.digitos == "2020" and lector.lectura.terminada
    assert pantalla == MARCA * 4 + "\r\n"
    assert "2" not in pantalla


def test_borrar_quita_el_ultimo() -> None:
    lector, _ = teclear("2021\x7f0\r")
    assert lector.lectura.digitos == "2020"


def test_el_teclado_numerico_sin_bloq_num_no_suma_y_avisa() -> None:
    # Lo que manda VTE con Bloq Num apagado: 2 = abajo, 0 = insertar.
    lector, pantalla = teclear("\x1b[B\x1b[2~\x1bOB\x1b[2~\r")
    assert lector.lectura.digitos == ""
    assert lector.lectura.hubo_otras_teclas
    assert pantalla == "\r\n"


def test_las_flechas_no_se_comen_los_digitos_que_siguen() -> None:
    lector, _ = teclear("\x1b[A20\x1b[5~20\r")
    assert lector.lectura.digitos == "2020"


def test_ctrl_c_cancela() -> None:
    lector, _ = teclear("20\x03")
    assert lector.lectura.cancelada
