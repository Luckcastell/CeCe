"""El pedido de contraseña cuando la contraseña se teclea en otro hilo.

El agente corre en un hilo de trabajo y le pide la contraseña al `Confirmador`
esperando una respuesta. En la consola eso es leer del teclado; en la ventana,
la respuesta llega del hilo de la interfaz, cuando alguien aprieta
«Autorizar». Este puente hace de punto de encuentro: `pedir_pin` avisa que hace
falta una contraseña y espera; la interfaz muestra la tarjeta y llama a
`responder` con lo que se tecleó, o con None si se canceló.

`abandonar` es para cuando la ventana se cierra con un pedido abierto: el
agente recibe None, la acción queda cancelada y el hilo termina. Nunca una
acción destructiva queda autorizada por omisión.
"""

from __future__ import annotations

import threading
from collections.abc import Callable

from ce_ce.core.seguridad.guardian import PedidoConfirmacion


class PuenteDeConfirmacion:
    def __init__(self, al_pedir: Callable[[PedidoConfirmacion], None]) -> None:
        # Se llama desde el hilo del agente: quien lo reciba tiene que pasarlo
        # a su propio hilo (en GTK, con GLib.idle_add).
        self._al_pedir = al_pedir
        self._candado = threading.Lock()
        self._listo = threading.Event()
        self._respuesta: str | None = None
        self._abandonado = False

    def pedir_pin(self, pedido: PedidoConfirmacion) -> str | None:
        with self._candado:
            if self._abandonado:
                return None
            self._listo.clear()
            self._respuesta = None
        self._al_pedir(pedido)
        self._listo.wait()
        with self._candado:
            return None if self._abandonado else self._respuesta

    def responder(self, pin: str | None) -> None:
        with self._candado:
            self._respuesta = pin
        self._listo.set()

    def abandonar(self) -> None:
        """Cancela el pedido abierto, y todos los que vengan."""
        with self._candado:
            self._abandonado = True
            self._respuesta = None
        self._listo.set()
