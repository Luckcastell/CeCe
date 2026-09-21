"""El bucle del agente con un motor de mentira: sin Ollama, sin red."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from ce_ce.core.cerebro import agente as modulo_agente
from ce_ce.core.cerebro.agente import Agente
from ce_ce.core.cerebro.mensajes import LlamadaHerramienta, Mensaje, Respuesta
from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.core.herramientas.registro import Registro
from ce_ce.core.seguridad import pin
from ce_ce.core.seguridad.guardian import Autorizacion, Guardian, PedidoConfirmacion

PIN_ACORDADO = "2020"


class MotorGuionado:
    """Contesta lo que se le indique, en orden, y guarda lo que recibió."""

    def __init__(self, *respuestas: Respuesta) -> None:
        self._respuestas = list(respuestas)
        self.recibido: list[tuple[Mensaje, ...]] = []

    def responder(
        self,
        mensajes: Sequence[Mensaje],
        herramientas: Sequence[dict[str, Any]],
        al_escribir: Callable[[str], None],
    ) -> Respuesta:
        self.recibido.append(tuple(mensajes))
        respuesta = self._respuestas.pop(0)
        if respuesta.texto:
            al_escribir(respuesta.texto)
        return respuesta


class Confirmador:
    def __init__(self, *respuestas: str | None) -> None:
        self._respuestas = list(respuestas)

    def pedir_pin(self, pedido: PedidoConfirmacion) -> str | None:
        return self._respuestas.pop(0)


class Oyente:
    def __init__(self) -> None:
        self.texto: list[str] = []
        self.acciones: list[tuple[str, Autorizacion]] = []

    def al_escribir(self, fragmento: str) -> None:
        self.texto.append(fragmento)

    def al_usar_herramienta(
        self, nombre: str, accion: str, autorizacion: Autorizacion, resultado: str
    ) -> None:
        self.acciones.append((accion, autorizacion))


class Papelera:
    def __init__(self) -> None:
        self.movidos: list[str] = []

    def mover(self, ruta: str) -> str:
        self.movidos.append(ruta)
        return f"movido {ruta}"


def armar(motor: MotorGuionado, *pines: str | None) -> tuple[Agente, Papelera]:
    papelera = Papelera()
    registro = Registro(
        [
            Herramienta(
                nombre="hora", descripcion="", ejecutar=lambda: "las 12", destructiva=False
            ),
            Herramienta(
                nombre="mover_a_papelera",
                descripcion="",
                ejecutar=papelera.mover,
                parametros=(Parametro("ruta", "string", ""),),
                describir=lambda ruta: f"Mover {ruta} a la papelera",
            ),
        ]
    )
    guardian = Guardian(
        Confirmador(*pines), lambda e: pin.verificar(e, pin.HASH_DE_FABRICA), intentos=3
    )
    return Agente(motor, registro, guardian), papelera


def pedir(nombre: str, **argumentos: Any) -> Respuesta:
    return Respuesta("", (LlamadaHerramienta(nombre, argumentos),))


def test_una_respuesta_sin_herramientas_vuelve_tal_cual() -> None:
    agente, _ = armar(MotorGuionado(Respuesta("Hola.")))
    oyente = Oyente()
    assert agente.enviar("hola", oyente) == "Hola."
    assert oyente.texto == ["Hola."]


def test_lo_inofensivo_se_ejecuta_y_el_resultado_vuelve_al_modelo() -> None:
    motor = MotorGuionado(pedir("hora"), Respuesta("Son las 12."))
    agente, _ = armar(motor)
    assert agente.enviar("¿qué hora es?") == "Son las 12."
    ultimo = motor.recibido[1][-1]
    assert (ultimo.rol, ultimo.herramienta, ultimo.contenido) == ("tool", "hora", "las 12")


def test_lo_destructivo_con_la_contrasena_se_hace() -> None:
    motor = MotorGuionado(pedir("mover_a_papelera", ruta="/tmp/a"), Respuesta("Listo."))
    agente, papelera = armar(motor, PIN_ACORDADO)
    oyente = Oyente()
    agente.enviar("borrá /tmp/a", oyente)
    assert papelera.movidos == ["/tmp/a"]
    assert oyente.acciones == [("Mover /tmp/a a la papelera", Autorizacion.CONCEDIDA)]


def test_lo_destructivo_sin_la_contrasena_no_se_hace() -> None:
    motor = MotorGuionado(pedir("mover_a_papelera", ruta="/tmp/a"), Respuesta("No se hizo."))
    agente, papelera = armar(motor, "1234", "9999", "2021")
    oyente = Oyente()
    agente.enviar("borrá /tmp/a", oyente)
    assert papelera.movidos == []
    assert oyente.acciones[0][1] is Autorizacion.PIN_INCORRECTO
    assert "no autorizó" in motor.recibido[1][-1].contenido


def test_cancelar_no_hace_nada() -> None:
    motor = MotorGuionado(pedir("mover_a_papelera", ruta="/tmp/a"), Respuesta("Ok."))
    agente, papelera = armar(motor, None)
    agente.enviar("borrá /tmp/a")
    assert papelera.movidos == []


def test_la_contrasena_nunca_llega_al_modelo() -> None:
    motor = MotorGuionado(pedir("mover_a_papelera", ruta="/tmp/a"), Respuesta("Listo."))
    agente, _ = armar(motor, "7777", PIN_ACORDADO)
    agente.enviar("borrá /tmp/a")
    todo = " ".join(m.contenido for vuelta in motor.recibido for m in vuelta)
    todo += " ".join(m.contenido for m in agente.historial)
    assert PIN_ACORDADO not in todo and "7777" not in todo


def test_una_herramienta_inventada_se_informa_al_modelo() -> None:
    motor = MotorGuionado(pedir("formatear_disco"), Respuesta("No puedo."))
    agente, _ = armar(motor)
    agente.enviar("formateá")
    assert "no existe" in motor.recibido[1][-1].contenido


def test_argumentos_malos_no_llegan_a_pedir_contrasena() -> None:
    # Sin pines en el confirmador: si se los pidiera, el test explotaría.
    motor = MotorGuionado(pedir("mover_a_papelera", archivo="/tmp/a"), Respuesta("Perdón."))
    agente, papelera = armar(motor)
    agente.enviar("borrá /tmp/a")
    assert papelera.movidos == []
    assert "argumentos" in motor.recibido[1][-1].contenido


def test_si_la_herramienta_falla_el_modelo_se_entera() -> None:
    def rota() -> str:
        raise OSError("disco lleno")

    motor = MotorGuionado(pedir("rota"), Respuesta("Falló."))
    agente, _ = armar(motor)
    agente._registro.agregar(  # noqa: SLF001
        Herramienta(nombre="rota", descripcion="", ejecutar=rota, destructiva=False)
    )
    assert agente.enviar("x") == "Falló."
    assert "disco lleno" in motor.recibido[1][-1].contenido


def test_el_bucle_de_herramientas_tiene_tope() -> None:
    motor = MotorGuionado(*[pedir("hora") for _ in range(modulo_agente.MAXIMO_DE_VUELTAS)])
    agente, _ = armar(motor)
    assert "corté" in agente.enviar("x")


def test_el_historial_se_recorta_por_turnos_enteros(monkeypatch: Any) -> None:
    monkeypatch.setattr(modulo_agente, "TURNOS_EN_MEMORIA", 2)
    motor = MotorGuionado(pedir("hora"), Respuesta("a"), Respuesta("b"), Respuesta("c"))
    agente, _ = armar(motor)
    for texto in ("uno", "dos", "tres"):
        agente.enviar(texto)
    roles = [m.rol for m in agente.historial]
    assert roles == ["system", "user", "assistant", "user", "assistant"]
    assert agente.historial[1].contenido == "dos"
