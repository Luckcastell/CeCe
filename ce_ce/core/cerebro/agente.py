"""El bucle del agente: preguntar al modelo, ejecutar lo que pida, repetir.

    mensaje del usuario
          │
          ▼
    ┌─► modelo ──── ¿pidió herramientas? ── no ──► respuesta final
    │                     │ sí
    │                     ▼
    │   por cada una: ¿existe? ¿argumentos válidos? ¿autoriza el guardián?
    │                     │
    └──── resultado ◄─────┘

El modelo nunca ejecuta nada: sólo pide. Que se haga o no lo deciden el
registro de herramientas y el guardián, en código.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, Protocol

from ce_ce import NOMBRE_ASISTENTE
from ce_ce.core.cerebro.mensajes import LlamadaHerramienta, Mensaje
from ce_ce.core.cerebro.motor import Motor
from ce_ce.core.herramientas.base import ArgumentosInvalidos
from ce_ce.core.herramientas.registro import Registro
from ce_ce.core.seguridad.guardian import Autorizacion, Guardian

log = logging.getLogger(__name__)

PROMPT_DE_SISTEMA = f"""\
Sos {NOMBRE_ASISTENTE}, un asistente personal que corre dentro de la computadora \
de tu usuario, una PC con Ubuntu. Hablás en español rioplatense.

Tus respuestas se leen en voz alta, así que escribí como se habla: frases \
cortas, sin markdown, sin listas, sin emojis, sin rutas largas salvo que te las \
pidan. Sé breve.

Tenés herramientas para actuar sobre la computadora. Usalas cuando hagan falta, \
y no inventes resultados: si no pudiste hacer algo, decilo.

Algunas acciones las tiene que confirmar el usuario escribiendo una contraseña. \
Eso lo resuelve el programa, no vos: nunca pidas la contraseña, no la sabés. Si \
una acción queda cancelada, avisá que no se hizo y no la vuelvas a intentar \
salvo que te lo pidan de nuevo."""

# Un modelo chico puede quedar pidiendo herramientas en círculo. Pasado este
# tope se corta, se avisa y se devuelve el control.
MAXIMO_DE_VUELTAS = 8
# Cuántos mensajes del usuario se conservan en el historial. El contexto de un
# modelo de 4B es chico, y con la charla larga empieza a olvidar el sistema.
TURNOS_EN_MEMORIA = 12


class Oyente(Protocol):
    """Lo que el agente cuenta mientras trabaja. Lo implementa la interfaz."""

    def al_escribir(self, fragmento: str) -> None: ...

    def al_usar_herramienta(
        self, nombre: str, accion: str, autorizacion: Autorizacion, resultado: str
    ) -> None: ...


class OyenteMudo:
    def al_escribir(self, fragmento: str) -> None:
        pass

    def al_usar_herramienta(
        self, nombre: str, accion: str, autorizacion: Autorizacion, resultado: str
    ) -> None:
        pass


class Agente:
    def __init__(
        self,
        motor: Motor,
        registro: Registro,
        guardian: Guardian,
        prompt_de_sistema: str = PROMPT_DE_SISTEMA,
    ) -> None:
        self._motor = motor
        self._registro = registro
        self._guardian = guardian
        self._sistema = Mensaje("system", prompt_de_sistema)
        self._historial: list[Mensaje] = []

    @property
    def historial(self) -> tuple[Mensaje, ...]:
        return (self._sistema, *self._historial)

    def olvidar(self) -> None:
        self._historial.clear()

    def enviar(self, texto: str, oyente: Oyente | None = None) -> str:
        """Procesa un mensaje del usuario y devuelve la respuesta final de Cece.

        Bloquea hasta terminar: la interfaz lo llama desde un hilo de trabajo.
        """
        oyente = oyente or OyenteMudo()
        self._historial.append(Mensaje("user", texto))
        self._recortar()

        for _ in range(MAXIMO_DE_VUELTAS):
            respuesta = self._motor.responder(
                self.historial, self._registro.esquemas(), oyente.al_escribir
            )
            self._historial.append(
                Mensaje("assistant", respuesta.texto, llamadas=respuesta.llamadas)
            )
            if not respuesta.llamadas:
                return respuesta.texto
            for llamada in respuesta.llamadas:
                resultado = self._ejecutar(llamada, oyente)
                self._historial.append(Mensaje("tool", resultado, herramienta=llamada.nombre))

        log.warning("El modelo superó las %d vueltas de herramientas", MAXIMO_DE_VUELTAS)
        aviso = "Me enredé con las herramientas y corté acá. ¿Me lo pedís de otra forma?"
        self._historial.append(Mensaje("assistant", aviso))
        oyente.al_escribir(aviso)
        return aviso

    def _ejecutar(self, llamada: LlamadaHerramienta, oyente: Oyente) -> str:
        herramienta = self._registro.buscar(llamada.nombre)
        if herramienta is None:
            return f"Error: no existe la herramienta «{llamada.nombre}»."
        try:
            argumentos = herramienta.validar(llamada.argumentos)
        except ArgumentosInvalidos as error:
            return f"Error en los argumentos de {llamada.nombre}: {error}."

        autorizacion = self._guardian.autorizar(herramienta, argumentos)
        accion = _describir(herramienta.describir_accion, argumentos, llamada.nombre)
        if not autorizacion.permite:
            resultado = f"El usuario no autorizó la acción ({autorizacion.value}); no se hizo nada."
            oyente.al_usar_herramienta(llamada.nombre, accion, autorizacion, resultado)
            return resultado

        try:
            resultado = herramienta.ejecutar(**argumentos)
        except Exception as error:
            log.exception("Falló la herramienta %s", llamada.nombre)
            resultado = f"Error al ejecutar {llamada.nombre}: {error}"
        oyente.al_usar_herramienta(llamada.nombre, accion, autorizacion, resultado)
        return resultado

    def _recortar(self) -> None:
        """Conserva los últimos turnos, cortando siempre antes de un mensaje del usuario.

        Cortar en otro lado podría dejar un resultado de herramienta sin la
        llamada que lo pidió, y eso confunde al modelo más que olvidar.
        """
        indices = [i for i, m in enumerate(self._historial) if m.rol == "user"]
        if len(indices) > TURNOS_EN_MEMORIA:
            del self._historial[: indices[-TURNOS_EN_MEMORIA]]


def _describir(
    describir: Callable[[dict[str, Any]], str], argumentos: dict[str, Any], nombre: str
) -> str:
    try:
        return describir(argumentos)
    except Exception:
        return nombre
