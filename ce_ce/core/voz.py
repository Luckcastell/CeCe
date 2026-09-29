"""Qué dice Cece en voz alta, y cuándo (PLAN.md §9, Fase 3).

Recibe los mismos avisos que la ventana —los fragmentos de la respuesta, las
acciones, el pedido de contraseña— desde el hilo de la charla, y decide qué
pasarle al lector:

- **Sólo lo que dice Cece**: ni las líneas de acción ni los avisos del programa.
- **Frase por frase, mientras se escribe**: la primera suena apenas está
  completa, y la siguiente se genera mientras tanto.
- **Si se pidió una acción, se espera al final del turno.** El programa puede
  corregir al modelo («ya estaba en la papelera» → lo borra igual) y lo
  corregido no tiene que oírse. Son respuestas cortas: la espera casi no se nota.
- **El pedido de contraseña se avisa en el acto**, con una frase fija: sirve si
  se está lejos de la pantalla, con los auriculares.
- **Se calla** al cortar, al mandar otro mensaje o al cambiar de charla.
- **Si la salida elegida no está** (los auriculares apagados), se calla o usa
  la predeterminada, según la configuración. PipeWire, si no, usaría la
  predeterminada por su cuenta.

No sabe nada de GTK ni de Piper: el lector y cómo saber si la salida está
llegan de afuera, y así se prueba con uno de mentira.
"""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Callable
from typing import Protocol

from ce_ce.core.conversacion import Entrada
from ce_ce.core.lectura.frases import AcumuladorDeFrases
from ce_ce.core.seguridad.guardian import PedidoConfirmacion

log = logging.getLogger(__name__)

# Pedido del usuario, textual.
AVISO_DE_CONTRASENA = "Para realizar esta tarea necesito confirmación por clave escrita."


def aviso_de_varias(cantidad: int) -> str:
    return (
        f"Estas {cantidad} tareas necesitan confirmación por clave escrita. Elegí en la "
        "pantalla cómo autorizarlas."
    )


# Lo que el prompt ya le pide al modelo que no escriba, por si igual aparece:
# leído en voz alta sería «asterisco asterisco».
_MARCAS = re.compile(r"(\*\*|__|`+|^#+\s*|^\s*[-*•]\s+)", re.M)
_EMOJIS = re.compile("[\U0001f300-\U0001faff\u2600-\u27bf\ufe0f]")


def para_leer(texto: str) -> str:
    """El texto sin lo que no se debe pronunciar."""
    limpio = _EMOJIS.sub("", _MARCAS.sub("", texto))
    return " ".join(limpio.split())


class Lector(Protocol):
    """Lo que hace falta de `LectorEnVozAlta`."""

    @property
    def esta_leyendo(self) -> bool: ...

    def encolar(self, texto: str) -> None: ...

    def callar(self) -> None: ...


class VozDeCece:
    def __init__(
        self,
        lector: Lector,
        activa: bool = True,
        salida_disponible: Callable[[], bool] = lambda: True,
        callar_si_falta: bool = True,
        al_faltar_la_salida: Callable[[], None] = lambda: None,
    ) -> None:
        self._lector = lector
        self.activa = activa
        # Si la salida elegida está conectada. Se pregunta una vez por turno.
        self._salida_disponible = salida_disponible
        self.callar_si_falta = callar_si_falta
        self._al_faltar_la_salida = al_faltar_la_salida
        self._candado = threading.Lock()
        self._acumulador = AcumuladorDeFrases()
        self._retener = False
        self._retenidas: list[str] = []
        self._habla_este_turno: bool | None = None
        # Con el micrófono abierto, Cece no habla: con parlantes, Whisper
        # transcribiría lo que ella misma dice.
        self.en_pausa = False

    # --- Lo que avisa la ventana --------------------------------------------------

    def empezar_turno(self, se_pidio_una_accion: bool) -> None:
        """Antes de mandar un mensaje: lo que estaba sonando se corta."""
        self.callar()
        with self._candado:
            self._retener = se_pidio_una_accion
            self._habla_este_turno = None

    def terminar_turno(self) -> None:
        """La charla quedó lista: se suelta lo retenido, si lo hubo."""
        with self._candado:
            frases = self._retenidas + self._acumulador.cerrar()
            self._retenidas = []
            self._retener = False
        for frase in frases:
            self._decir(frase)

    def callar(self) -> None:
        with self._candado:
            self._retenidas = []
            self._acumulador = AcumuladorDeFrases()
        self._lector.callar()

    # --- Lo que avisa la charla (desde su hilo) ----------------------------------

    def al_empezar_respuesta(self) -> None:
        with self._candado:
            self._acumulador = AcumuladorDeFrases()

    def al_escribir(self, fragmento: str) -> None:
        with self._candado:
            # Sin nada sonando, el primer pedazo sale corto: empezar a hablar
            # cuanto antes es lo que más se nota.
            frases = self._acumulador.agregar_texto(
                fragmento, apurado=not self._lector.esta_leyendo
            )
            if self._retener:
                self._retenidas += frases
                return
        for frase in frases:
            self._decir(frase)

    def al_terminar_respuesta(self, entrada: Entrada) -> None:
        with self._candado:
            frases = self._acumulador.cerrar()
            if self._retener:
                self._retenidas += frases
                return
        for frase in frases:
            self._decir(frase)

    def al_descartar_respuesta(self) -> None:
        """El programa corrigió a Cece: lo que venía diciendo no vale."""
        with self._candado:
            self._retenidas = []
            self._acumulador = AcumuladorDeFrases()
            retenia = self._retener
        if not retenia:
            # Ya pudo haber empezado a sonar: se corta.
            self._lector.callar()

    def al_pedir_confirmacion(self, pedido: PedidoConfirmacion) -> None:
        if pedido.elegir:
            self._decir(aviso_de_varias(len(pedido.acciones)))
        # Sólo la primera vez: en un reintento la persona ya está mirando la
        # tarjeta, y después de elegir de a cuántas, también.
        elif not pedido.hubo_error and not pedido.acciones:
            self._decir(AVISO_DE_CONTRASENA)

    # --- Lo que dice por su cuenta (Fase 6) --------------------------------------

    def avisar(self, frase: str) -> None:
        """Un recordatorio o la batería: no hay turno, así que se pregunta en el acto
        si la salida está."""
        texto = para_leer(frase)
        if not texto or not self.activa or self.en_pausa:
            return
        if not self._salida_disponible():
            self._al_faltar_la_salida()
            if self.callar_si_falta:
                return
        self._lector.encolar(texto)

    # --- Internos -------------------------------------------------------------

    def _decir(self, frase: str) -> None:
        texto = para_leer(frase)
        if not texto or not self.activa or self.en_pausa or not self._puede_hablar():
            return
        self._lector.encolar(texto)

    def _puede_hablar(self) -> bool:
        with self._candado:
            if self._habla_este_turno is None:
                disponible = self._salida_disponible()
                if not disponible:
                    log.info("La salida elegida no está conectada")
                    self._al_faltar_la_salida()
                self._habla_este_turno = disponible or not self.callar_si_falta
            return self._habla_este_turno
