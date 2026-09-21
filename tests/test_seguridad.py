"""La contraseña y el guardián: toda acción destructiva pasa por acá o no pasa."""

from __future__ import annotations

from typing import Any

import pytest

from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.core.seguridad import pin
from ce_ce.core.seguridad.guardian import Autorizacion, Guardian, PedidoConfirmacion

PIN_ACORDADO = "2020"


class Confirmador:
    """Devuelve, en orden, lo que se le indique; registra cada pedido."""

    def __init__(self, *respuestas: str | None | Exception) -> None:
        self._respuestas = list(respuestas)
        self.pedidos: list[PedidoConfirmacion] = []

    def pedir_pin(self, pedido: PedidoConfirmacion) -> str | None:
        self.pedidos.append(pedido)
        respuesta = self._respuestas.pop(0)
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta


def guardian(confirmador: Confirmador, intentos: int = 3) -> Guardian:
    return Guardian(
        confirmador, lambda escrito: pin.verificar(escrito, pin.HASH_DE_FABRICA), intentos
    )


def _borrar(ruta: str) -> str:
    return f"borrado {ruta}"


BORRAR = Herramienta(
    nombre="borrar",
    descripcion="",
    ejecutar=_borrar,
    parametros=(Parametro("ruta", "string", ""),),
    describir=lambda ruta: f"Borrar {ruta}",
)
HORA = Herramienta(nombre="hora", descripcion="", ejecutar=lambda: "12", destructiva=False)
ARGS: dict[str, Any] = {"ruta": "/tmp/x"}


# --- La contraseña ---------------------------------------------------------


def test_la_de_fabrica_es_la_acordada() -> None:
    assert pin.verificar(PIN_ACORDADO, pin.HASH_DE_FABRICA)
    assert not pin.verificar("2021", pin.HASH_DE_FABRICA)


def test_un_hash_nuevo_verifica_y_no_repite_sal() -> None:
    uno, otro = pin.hashear("123456"), pin.hashear("123456")
    assert uno != otro
    assert pin.verificar("123456", uno) and pin.verificar("123456", otro)


@pytest.mark.parametrize("malo", ["", "123", "1234567890123", "12a4", "２０２０", "²020", " 2020"])
def test_solo_numeros_ascii_de_4_a_12(malo: str) -> None:
    assert not pin.es_pin_valido(malo)
    with pytest.raises(ValueError):
        pin.hashear(malo)


@pytest.mark.parametrize("roto", ["", "2020", "scrypt$zz$00", "md5$00$00", "scrypt$00$abcd"])
def test_un_hash_roto_no_autoriza_nunca(roto: str) -> None:
    assert not pin.es_hash_valido(roto)
    assert not pin.verificar(PIN_ACORDADO, roto)


# --- El guardián -----------------------------------------------------------


def test_lo_inofensivo_no_pide_nada() -> None:
    confirmador = Confirmador()
    assert guardian(confirmador).autorizar(HORA, {}) is Autorizacion.NO_HACE_FALTA
    assert confirmador.pedidos == []


def test_una_herramienta_es_destructiva_si_no_dice_lo_contrario() -> None:
    assert Herramienta(nombre="x", descripcion="", ejecutar=lambda: "").destructiva


def test_con_la_contrasena_correcta_se_autoriza() -> None:
    confirmador = Confirmador(PIN_ACORDADO)
    assert guardian(confirmador).autorizar(BORRAR, ARGS) is Autorizacion.CONCEDIDA
    assert confirmador.pedidos[0].accion == "Borrar /tmp/x"


def test_se_puede_errar_y_despues_acertar() -> None:
    confirmador = Confirmador("1111", PIN_ACORDADO)
    assert guardian(confirmador).autorizar(BORRAR, ARGS) is Autorizacion.CONCEDIDA
    assert [p.hubo_error for p in confirmador.pedidos] == [False, True]
    assert [p.intentos_restantes for p in confirmador.pedidos] == [3, 2]


def test_agotar_los_intentos_rechaza() -> None:
    confirmador = Confirmador("1", "2", "3")
    assert guardian(confirmador).autorizar(BORRAR, ARGS) is Autorizacion.PIN_INCORRECTO
    assert len(confirmador.pedidos) == 3


def test_cancelar_rechaza_sin_mas_intentos() -> None:
    confirmador = Confirmador(None)
    assert guardian(confirmador).autorizar(BORRAR, ARGS) is Autorizacion.CANCELADA
    assert len(confirmador.pedidos) == 1


def test_si_el_dialogo_falla_se_rechaza() -> None:
    confirmador = Confirmador(RuntimeError("se cerró la ventana"))
    assert guardian(confirmador).autorizar(BORRAR, ARGS) is Autorizacion.CANCELADA


def test_con_un_hash_roto_nada_destructivo_pasa() -> None:
    bloqueado = Guardian(Confirmador(PIN_ACORDADO), lambda e: pin.verificar(e, "roto"), 1)
    assert bloqueado.autorizar(BORRAR, ARGS) is Autorizacion.PIN_INCORRECTO
