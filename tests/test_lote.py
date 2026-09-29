"""Varias acciones con contraseña pedidas juntas (29/09/2026): se elige de a
cuántas autorizarlas —una por una, de a 10 o todas— y cada grupo lleva una
contraseña con todas sus acciones a la vista."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from ce_ce.core.cerebro.agente import Agente
from ce_ce.core.cerebro.mensajes import LlamadaHerramienta, Mensaje, Respuesta
from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.core.herramientas.registro import Registro
from ce_ce.core.seguridad.guardian import (
    Autorizacion,
    Guardian,
    PedidoConfirmacion,
    tamanios,
)

PIN = "2020"


class MotorGuionado:
    def __init__(self, *respuestas: Respuesta) -> None:
        self._respuestas = list(respuestas)

    def responder(
        self,
        _m: Sequence[Mensaje],
        _h: Sequence[dict[str, Any]],
        al_escribir: Callable[[str], None],
    ) -> Respuesta:
        respuesta = self._respuestas.pop(0)
        if respuesta.texto:
            al_escribir(respuesta.texto)
        return respuesta


class Oyente:
    def __init__(self) -> None:
        self.acciones: list[tuple[str, Autorizacion]] = []

    def al_escribir(self, fragmento: str) -> None:
        pass

    def al_usar_herramienta(
        self, nombre: str, accion: str, autorizacion: Autorizacion, resultado: str, error: str = ""
    ) -> None:
        self.acciones.append((accion, autorizacion))


class Papelera:
    def __init__(self) -> None:
        self.movidos: list[str] = []

    def mover(self, ruta: str) -> str:
        self.movidos.append(ruta)
        return f"movido {ruta}"


class Confirmador:
    """Contesta en orden y anota qué se le pidió."""

    def __init__(self, *respuestas: str | None) -> None:
        self._respuestas = list(respuestas)
        self.pedidos: list[PedidoConfirmacion] = []

    def pedir_pin(self, pedido: PedidoConfirmacion) -> str | None:
        self.pedidos.append(pedido)
        return self._respuestas.pop(0)


def armar(cantidad: int, *respuestas: str | None) -> tuple[Agente, Papelera, Confirmador]:
    """Un modelo que pide `cantidad` papeleras juntas (y la hora, que no pide nada)."""
    papelera = Papelera()
    confirmador = Confirmador(*respuestas)
    registro = Registro([
        Herramienta(nombre="hora", descripcion="", ejecutar=lambda: "las 12", destructiva=False),
        Herramienta(
            nombre="mover_a_papelera", descripcion="", ejecutar=papelera.mover,
            parametros=(Parametro("ruta", "string", ""),),
            describir=lambda ruta: f"Mover {ruta} a la papelera",
            # «falta.txt» no existe: no entra en el lote ni pide nada.
            comprobar=lambda ruta: "No existe." if ruta == "falta.txt" else None,
        ),
    ])  # fmt: skip
    llamadas = [LlamadaHerramienta("hora", {})] + [
        LlamadaHerramienta("mover_a_papelera", {"ruta": f"n{i}.txt"})
        for i in range(1, cantidad + 1)
    ]
    motor = MotorGuionado(Respuesta("", tuple(llamadas)), Respuesta("Listo."))
    guardian = Guardian(confirmador, lambda e: e == PIN, intentos=2)
    return Agente(motor, registro, guardian), papelera, confirmador


def elegidos(confirmador: Confirmador) -> list[PedidoConfirmacion]:
    return [p for p in confirmador.pedidos if p.elegir]


def contrasenas(confirmador: Confirmador) -> list[PedidoConfirmacion]:
    return [p for p in confirmador.pedidos if not p.elegir]


def test_las_opciones_segun_cuantas_son() -> None:
    assert tamanios(1) == (1,)
    assert tamanios(5) == (1, 5)
    assert tamanios(10) == (1, 10)
    assert tamanios(20) == (1, 10, 20)


def test_todas_juntas_una_sola_contrasena_con_todas_a_la_vista() -> None:
    agente, papelera, confirmador = armar(3, "3", PIN)
    oyente = Oyente()
    agente.enviar("borrá n1, n2 y n3", oyente)
    eleccion, clave = confirmador.pedidos
    assert eleccion.elegir == (1, 3) and eleccion.acciones == (
        "Mover n1.txt a la papelera", "Mover n2.txt a la papelera", "Mover n3.txt a la papelera",
    )  # fmt: skip
    assert clave.acciones == eleccion.acciones and "3 acciones" in clave.accion
    assert papelera.movidos == ["n1.txt", "n2.txt", "n3.txt"]
    # En la charla, cada una por separado, como siempre.
    assert [a for _t, a in oyente.acciones].count(Autorizacion.CONCEDIDA) == 3


def test_una_por_una_es_como_siempre() -> None:
    agente, papelera, confirmador = armar(3, "1", PIN, None, PIN)
    agente.enviar("borrá n1, n2 y n3", Oyente())
    assert len(elegidos(confirmador)) == 1
    assert [p.accion for p in contrasenas(confirmador)] == [
        "Mover n1.txt a la papelera", "Mover n2.txt a la papelera", "Mover n3.txt a la papelera",
    ]  # fmt: skip
    assert all(not p.acciones for p in contrasenas(confirmador))
    assert papelera.movidos == ["n1.txt", "n3.txt"]  # la segunda, cancelada


def test_de_a_10_una_contrasena_por_grupo() -> None:
    agente, papelera, confirmador = armar(23, "10", PIN, PIN, PIN)
    agente.enviar("borrá esos 23", Oyente())
    assert elegidos(confirmador)[0].elegir == (1, 10, 23)
    assert [len(p.acciones) for p in contrasenas(confirmador)] == [10, 10, 3]
    assert len(papelera.movidos) == 23


def test_cancelar_un_grupo_no_hace_ese_grupo_y_el_siguiente_se_pregunta() -> None:
    agente, papelera, confirmador = armar(12, "10", None, PIN)
    agente.enviar("borrá esos 12", Oyente())
    assert papelera.movidos == ["n11.txt", "n12.txt"]


def test_cancelar_la_eleccion_no_hace_nada_ni_pide_contrasena() -> None:
    agente, papelera, confirmador = armar(3, None)
    oyente = Oyente()
    agente.enviar("borrá n1, n2 y n3", oyente)
    assert papelera.movidos == [] and len(confirmador.pedidos) == 1
    assert [a for _t, a in oyente.acciones].count(Autorizacion.CANCELADA) == 3


def test_una_eleccion_que_no_se_ofrecio_es_no() -> None:
    agente, papelera, confirmador = armar(3, "7")
    agente.enviar("borrá n1, n2 y n3", Oyente())
    assert papelera.movidos == [] and len(confirmador.pedidos) == 1


def test_la_contrasena_mal_no_hace_el_grupo() -> None:
    agente, papelera, confirmador = armar(3, "3", "1111", "1111")
    agente.enviar("borrá n1, n2 y n3", Oyente())
    assert papelera.movidos == []
    assert [p.hubo_error for p in contrasenas(confirmador)] == [False, True]


def test_una_sola_con_contrasena_no_pregunta_de_a_cuantas() -> None:
    agente, papelera, confirmador = armar(1, PIN)
    agente.enviar("borrá n1", Oyente())
    assert not elegidos(confirmador) and papelera.movidos == ["n1.txt"]


def test_lo_imposible_no_entra_en_el_lote() -> None:
    agente, papelera, confirmador = armar(2, "2", PIN)
    motor: Any = agente._motor
    motor._respuestas[0] = Respuesta("", motor._respuestas[0].llamadas + (
        LlamadaHerramienta("mover_a_papelera", {"ruta": "falta.txt"}),
    ))  # fmt: skip
    agente.enviar("borrá n1, n2 y falta", Oyente())
    assert len(elegidos(confirmador)[0].acciones) == 2
    assert papelera.movidos == ["n1.txt", "n2.txt"]


def test_lo_autorizado_no_vale_para_el_pedido_siguiente() -> None:
    agente, papelera, confirmador = armar(2, "2", PIN, PIN)
    agente.enviar("borrá n1 y n2", Oyente())
    motor: Any = agente._motor
    motor._respuestas = [
        Respuesta("", (LlamadaHerramienta("mover_a_papelera", {"ruta": "n1.txt"}),)),
        Respuesta("Listo."),
    ]
    agente.enviar("borrá n1 otra vez", Oyente())
    assert len(contrasenas(confirmador)) == 2  # la segunda vez, se pidió de nuevo
