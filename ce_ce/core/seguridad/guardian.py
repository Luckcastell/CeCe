"""El que se interpone entre el modelo y cualquier acción destructiva.

El modelo sólo *pide* ejecutar una herramienta; quien decide si se ejecuta es
este módulo, y la decisión no pasa por el modelo en ningún momento:

- Qué es destructivo lo dice el código de cada herramienta, no el modelo.
- La frase que se muestra al pedir confirmación la arma la herramienta a partir
  de los argumentos reales, no la redacta el modelo: si la escribiera él,
  podría describir una cosa y hacer otra.
- La contraseña la pide la interfaz **escrita** y se verifica acá. Nunca entra
  al historial que ve el modelo, así que no la puede repetir ni filtrar.
- Ante cualquier duda —una excepción, un cierre del diálogo, un hash roto— la
  respuesta es no.

La voz no puede confirmar nada: lo que se dicta llega al chat como un mensaje
más, y un mensaje nunca llega hasta acá (PLAN.md §6).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any, Protocol

from ce_ce.core.herramientas.base import Herramienta

log = logging.getLogger(__name__)


class Autorizacion(Enum):
    NO_HACE_FALTA = "no hace falta"
    CONCEDIDA = "concedida"
    CANCELADA = "cancelada"
    PIN_INCORRECTO = "contraseña incorrecta"

    @property
    def permite(self) -> bool:
        return self in (Autorizacion.NO_HACE_FALTA, Autorizacion.CONCEDIDA)


@dataclass(frozen=True)
class PedidoConfirmacion:
    herramienta: str
    # Lo que se va a hacer, armado por el código de la herramienta.
    accion: str
    intentos_restantes: int
    # Verdadero a partir del segundo intento, para que la interfaz lo diga.
    hubo_error: bool = False


class Confirmador(Protocol):
    """Lo implementa la interfaz escrita: la consola o la ventana.

    Devuelve lo que se tecleó, o None si se canceló. Tiene que salir de un campo
    de texto que la persona escribe a mano; nunca del dictado.
    """

    def pedir_pin(self, pedido: PedidoConfirmacion) -> str | None: ...


class Guardian:
    def __init__(
        self,
        confirmador: Confirmador,
        verificar: Callable[[str], bool],
        intentos: int = 3,
    ) -> None:
        self._confirmador = confirmador
        self._verificar = verificar
        self._intentos = max(1, intentos)

    def cambiar_intentos(self, intentos: int) -> None:
        """Desde Preferencias: vale para la próxima contraseña que se pida."""
        self._intentos = max(1, intentos)

    def autorizar(self, herramienta: Herramienta, argumentos: dict[str, Any]) -> Autorizacion:
        if not herramienta.destructiva:
            return Autorizacion.NO_HACE_FALTA
        if herramienta.inofensiva_si is not None:
            try:
                if herramienta.inofensiva_si(**argumentos):
                    return Autorizacion.NO_HACE_FALTA
            except Exception:
                # Si no se puede saber, se pide la clave: el error barato.
                log.exception(
                    "Falló inofensiva_si de %s; se pide la contraseña", herramienta.nombre
                )

        try:
            accion = herramienta.describir_accion(argumentos)
        except Exception:
            log.exception("No se pudo describir la acción de %s; se rechaza", herramienta.nombre)
            return Autorizacion.CANCELADA

        for intento in range(self._intentos):
            pedido = PedidoConfirmacion(
                herramienta=herramienta.nombre,
                accion=accion,
                intentos_restantes=self._intentos - intento,
                hubo_error=intento > 0,
            )
            try:
                pin = self._confirmador.pedir_pin(pedido)
            except Exception:
                log.exception("Falló el pedido de confirmación; se rechaza la acción")
                return Autorizacion.CANCELADA
            if pin is None:
                log.info("Acción cancelada: %s", accion)
                return Autorizacion.CANCELADA
            if self._verificar(pin):
                log.info("Acción autorizada: %s", accion)
                return Autorizacion.CONCEDIDA

        log.warning("Acción rechazada tras %d intentos: %s", self._intentos, accion)
        return Autorizacion.PIN_INCORRECTO
