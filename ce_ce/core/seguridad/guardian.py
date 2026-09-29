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

Varias acciones pedidas juntas (29/09/2026, pedido del usuario): se elige cómo
autorizarlas —una por una, de a 10 o todas juntas— y cada grupo lleva una
contraseña, con **todas** sus acciones a la vista. La elección también sale de
la interfaz (un botón), nunca de la charla.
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


# De a cuántas se autorizan las acciones de un lote, además de una por una y
# todas juntas.
DE_A_VARIAS = 10


@dataclass(frozen=True)
class PedidoConfirmacion:
    herramienta: str
    # Lo que se va a hacer, armado por el código de la herramienta. Con varias
    # acciones, un resumen («Borrar 20 contactos…»): el detalle va en `acciones`.
    accion: str
    intentos_restantes: int
    # Verdadero a partir del segundo intento, para que la interfaz lo diga.
    hubo_error: bool = False
    # Las acciones que autoriza esta contraseña, cuando son más de una.
    acciones: tuple[str, ...] = ()
    # Si no está vacío, no se pide la contraseña: se elige de a cuántas
    # autorizar (`tamanios`), y la respuesta es el número elegido, o None.
    elegir: tuple[int, ...] = ()


def tamanios(cantidad: int) -> tuple[int, ...]:
    """Las opciones para `cantidad` acciones: una por una, de a 10 (si son
    más de 10) y todas juntas."""
    opciones = [1]
    if cantidad > DE_A_VARIAS:
        opciones.append(DE_A_VARIAS)
    if cantidad > 1:
        opciones.append(cantidad)
    return tuple(opciones)


class Confirmador(Protocol):
    """Lo implementa la interfaz escrita: la consola o la ventana.

    Devuelve lo que se tecleó, o None si se canceló. Tiene que salir de un campo
    de texto que la persona escribe a mano; nunca del dictado.
    """

    def pedir_pin(self, pedido: PedidoConfirmacion) -> str | None: ...


def resumen_de(acciones: list[str]) -> str:
    return f"{len(acciones)} acciones que no se pueden deshacer"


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

    def necesita_contrasena(self, herramienta: Herramienta, argumentos: dict[str, Any]) -> bool:
        if not herramienta.destructiva:
            return False
        if herramienta.inofensiva_si is not None:
            try:
                if herramienta.inofensiva_si(**argumentos):
                    return False
            except Exception:
                # Si no se puede saber, se pide la clave: el error barato.
                log.exception(
                    "Falló inofensiva_si de %s; se pide la contraseña", herramienta.nombre
                )
        return True

    def autorizar(self, herramienta: Herramienta, argumentos: dict[str, Any]) -> Autorizacion:
        if not self.necesita_contrasena(herramienta, argumentos):
            return Autorizacion.NO_HACE_FALTA
        try:
            accion = herramienta.describir_accion(argumentos)
        except Exception:
            log.exception("No se pudo describir la acción de %s; se rechaza", herramienta.nombre)
            return Autorizacion.CANCELADA
        return self.autorizar_acciones(herramienta.nombre, [accion])

    def elegir_de_a_cuantas(self, acciones: list[str]) -> int | None:
        """De a cuántas autorizar un lote (1, 10 o todas), o None si se canceló."""
        opciones = tamanios(len(acciones))
        pedido = PedidoConfirmacion(
            herramienta="",
            accion=resumen_de(acciones),
            intentos_restantes=self._intentos,
            acciones=tuple(acciones),
            elegir=opciones,
        )
        try:
            respuesta = self._confirmador.pedir_pin(pedido)
        except Exception:
            log.exception("Falló la elección de cómo autorizar; se rechaza el lote")
            return None
        if respuesta is None or not respuesta.isascii() or not respuesta.isdigit():
            return None
        # Sólo una de las opciones ofrecidas: otra cosa es no.
        return int(respuesta) if int(respuesta) in opciones else None

    def autorizar_acciones(self, herramienta: str, acciones: list[str]) -> Autorizacion:
        """Una contraseña para todas estas acciones, que se muestran enteras."""
        if not acciones:
            return Autorizacion.CANCELADA
        accion = acciones[0] if len(acciones) == 1 else resumen_de(acciones)
        detalle = tuple(acciones) if len(acciones) > 1 else ()
        for intento in range(self._intentos):
            pedido = PedidoConfirmacion(
                herramienta=herramienta,
                accion=accion,
                intentos_restantes=self._intentos - intento,
                hubo_error=intento > 0,
                acciones=detalle,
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
                log.info("Acción autorizada: %s", "; ".join(acciones))
                return Autorizacion.CONCEDIDA

        log.warning("Acción rechazada tras %d intentos: %s", self._intentos, accion)
        return Autorizacion.PIN_INCORRECTO
