"""El bucle del agente con un motor de mentira: sin Ollama, sin red."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import pytest

from ce_ce.core.cerebro import agente as modulo_agente
from ce_ce.core.cerebro.agente import AVISO_DE_PROMESA, Agente, promete
from ce_ce.core.cerebro.mensajes import LlamadaHerramienta, Mensaje, Respuesta
from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.core.herramientas.registro import Registro
from ce_ce.core.herramientas.sistema import MOVER_A_PAPELERA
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
        self,
        nombre: str,
        accion: str,
        autorizacion: Autorizacion,
        resultado: str,
        error: str = "",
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
                disparadores=MOVER_A_PAPELERA.disparadores,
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


# --- Las promesas sin acción ----------------------------------------------------


@pytest.mark.parametrize(
    "texto",
    [
        "Voy a abrir la calculadora para vos.",
        "Vamos a abrir la calculadora.",
        'voy a crear el archivo "Pruebas1.txt" en Descargas.',
        "Me faltó verificar. ¿Querés que lo haga de nuevo?",
        "Enseguida lo reviso.",
    ],
)
def test_detecta_las_promesas(texto: str) -> None:
    assert promete(texto)


@pytest.mark.parametrize(
    "texto",
    [
        "Listo, ya está en la papelera.",
        "Son las 15:40.",
        "Eso todavía no lo puedo hacer.",
        "En Descargas hay tres archivos.",
        "No se hizo porque cancelaste.",
    ],
)
def test_no_confunde_lo_que_no_es_promesa(texto: str) -> None:
    assert not promete(texto)


def test_si_promete_sin_actuar_se_le_insiste_una_vez() -> None:
    motor = MotorGuionado(
        Respuesta("Voy a mirar la hora."), pedir("hora"), Respuesta("Son las 12.")
    )
    agente, _ = armar(motor)
    assert agente.enviar("¿qué hora es?") == "Son las 12."
    # El aviso le llegó al modelo, como mensaje aparte.
    assert motor.recibido[1][-1].contenido == AVISO_DE_PROMESA


def test_si_vuelve_a_prometer_no_se_insiste_de_nuevo() -> None:
    motor = MotorGuionado(Respuesta("Voy a hacerlo."), Respuesta("Ahora lo hago."))
    agente, _ = armar(motor)
    assert agente.enviar("hacé algo") == "Ahora lo hago."
    assert len(motor.recibido) == 2


# --- Los resultados viejos --------------------------------------------------------


def test_los_resultados_de_pedidos_anteriores_llegan_marcados_como_viejos() -> None:
    motor = MotorGuionado(
        pedir("hora"), Respuesta("Son las 12."), pedir("hora"), Respuesta("Son las 13.")
    )
    agente, _ = armar(motor)
    agente.enviar("¿qué hora es?")
    agente.enviar("¿y ahora?")
    # En el segundo pedido, al pedir de nuevo la hora, el modelo ve el
    # resultado de antes marcado como viejo y el nuevo tal cual.
    herramientas = [m for m in motor.recibido[-1] if m.rol == "tool"]
    assert herramientas[0].contenido.startswith(modulo_agente.RESULTADO_VIEJO)
    assert herramientas[1].contenido == "las 12"
    # El historial propio no se toca: sólo lo que se le pasa al modelo.
    assert not any(m.contenido.startswith(modulo_agente.RESULTADO_VIEJO) for m in agente.historial)


# --- Las acciones pedidas y no hechas -------------------------------------------


def test_si_le_piden_eliminar_y_no_llama_a_la_papelera_se_le_insiste() -> None:
    motor = MotorGuionado(
        Respuesta("Ya está en la papelera."),
        pedir("mover_a_papelera", ruta="/tmp/a"),
        Respuesta("Listo."),
    )
    agente, papelera = armar(motor, PIN_ACORDADO)
    assert agente.enviar("eliminá /tmp/a") == "Listo."
    assert papelera.movidos == ["/tmp/a"]
    assert "mover_a_papelera" in motor.recibido[1][-1].contenido


def test_si_la_llamo_no_se_insiste() -> None:
    motor = MotorGuionado(pedir("mover_a_papelera", ruta="/tmp/a"), Respuesta("Listo."))
    agente, _ = armar(motor, PIN_ACORDADO)
    agente.enviar("borrá /tmp/a")
    assert len(motor.recibido) == 2


@pytest.mark.parametrize(
    "texto",
    [
        "eliminá prueba.txt",
        "Borralo",
        "tirá eso",
        "mandalo a la papelera",
        "pasá eso a la papelera",
    ],
)
def test_los_pedidos_de_borrar_se_reconocen(texto: str) -> None:
    from ce_ce.core.cerebro.agente import _plano

    assert MOVER_A_PAPELERA.la_piden(_plano(texto))


@pytest.mark.parametrize(
    "texto",
    ["no borres nada", "¿qué hay en la papelera?", "¿qué hora es?", "no elimines eso"],
)
def test_lo_que_no_es_un_pedido_de_borrar_no_se_confunde(texto: str) -> None:
    from ce_ce.core.cerebro.agente import _plano

    assert not MOVER_A_PAPELERA.la_piden(_plano(texto))
