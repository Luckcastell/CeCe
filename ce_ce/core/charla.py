"""Una charla con Cece: el agente, la transcripción y su guardado, juntos.

Es lo que usa la interfaz, sin saber nada de GTK: la ventana le pasa lo que se
escribió (o, desde la Fase 4, lo que se dictó) y escucha lo que va pasando por
un `OyenteDeCharla`. Los avisos llegan **desde el hilo de trabajo** que llamó a
`enviar`; quien los reciba tiene que llevarlos a su propio hilo.

La charla en curso vive en memoria. Se escribe al disco sólo al guardarla, a
mano o con el autoguardado; `sin_guardar` dice si hay algo que se perdería.

Una respuesta de Cece puede venir en pedazos: el modelo escribe algo («Voy a
fijarme…»), pide una herramienta y después sigue. Cada pedazo es un mensaje
propio en la transcripción, con la acción en el medio, que es como pasó.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from enum import Enum
from typing import Protocol

from ce_ce.core.cerebro.agente import Agente
from ce_ce.core.cerebro.claude import AgenteConClaude, Uso
from ce_ce.core.cerebro.enrutador import Enrutador
from ce_ce.core.cerebro.motor import Motor, MotorNoDisponible
from ce_ce.core.config import ConfigClaude
from ce_ce.core.conversacion import Entrada, Origen, Quien
from ce_ce.core.herramientas.registro import Registro
from ce_ce.core.historial import CharlaAbierta, CharlaGuardada, Historial
from ce_ce.core.seguridad.guardian import Autorizacion, Guardian, PedidoConfirmacion
from ce_ce.core.seguridad.puente import PuenteDeConfirmacion

log = logging.getLogger(__name__)


class Estado(Enum):
    LISTA = "Lista"
    PENSANDO = "Pensando…"
    ESPERANDO_CONTRASENA = "Esperando la contraseña"


class OyenteDeCharla(Protocol):
    def al_agregar(self, entrada: Entrada) -> None:
        """Una entrada completa: lo que dijo el usuario, una acción o un aviso."""

    def al_empezar_respuesta(self) -> None:
        """Cece empieza un mensaje; lo que siga en `al_escribir` es de él."""

    def al_escribir(self, fragmento: str) -> None: ...

    def al_terminar_respuesta(self, entrada: Entrada) -> None:
        """El mensaje que se venía escribiendo, ya completo."""

    def al_descartar_respuesta(self) -> None:
        """El mensaje que se venía escribiendo no vale: el programa corrigió a Cece."""

    def al_pedir_confirmacion(self, pedido: PedidoConfirmacion) -> None:
        """Hay que pedir la contraseña; la respuesta va a `responder_confirmacion`."""

    def al_cambiar_estado(self, estado: Estado) -> None: ...


class _Cortado(Exception):
    pass


class Charla:
    def __init__(
        self,
        motor: Motor,
        registro: Registro,
        verificar: Callable[[str], bool],
        oyente: OyenteDeCharla,
        historial: Historial | None = None,
        intentos: int = 3,
        autoguardado: bool = False,
        recuerdos: Callable[[], str] | None = None,
        enrutador: Enrutador | None = None,
        claude: ConfigClaude | None = None,
    ) -> None:
        self._oyente = oyente
        self._historial = historial
        self.autoguardado = autoguardado
        # La charla en curso: lo que se muestra y, si se guarda, lo que se escribe.
        self.entradas: list[Entrada] = []
        self.id: int | None = None
        self.nombre = ""
        self.sin_guardar = False
        self._puente = PuenteDeConfirmacion(self._pedir_confirmacion)
        self._guardian = Guardian(self._puente, verificar, intentos)
        claude = claude or ConfigClaude()
        # Con Claude apagado, el agente local hace todo (core/cerebro/claude.py).
        self._agente = AgenteConClaude(
            Agente(
                motor,
                registro,
                self._guardian,
                recuerdos=recuerdos,
                enrutador=enrutador,
            ),
            usar=claude.usar,
            modelo=claude.modelo,
            recuerdos=recuerdos,
        )
        self._candado = threading.Lock()
        self._cortar = threading.Event()
        self._segmento: list[str] | None = None
        self.estado = Estado.LISTA

    def cambiar_enrutador(self, enrutador: Enrutador) -> None:
        with self._candado:
            self._agente.cambiar_enrutador(enrutador)

    def cambiar_motor(self, motor: Motor) -> None:
        with self._candado:
            self._agente.cambiar_motor(motor)

    def cambiar_intentos(self, intentos: int) -> None:
        self._guardian.cambiar_intentos(intentos)

    def cambiar_claude(self, claude: ConfigClaude) -> None:
        with self._candado:
            self._agente.cambiar(claude.usar, claude.modelo)

    @property
    def claude_activo(self) -> bool:
        return self._agente.activo

    @property
    def uso_de_claude(self) -> Uso:
        """Cuánto va del plan de Claude, según el último pedido."""
        return self._agente.uso

    def pide_una_accion(self, texto: str) -> bool:
        """Si el mensaje pide hacer algo: la voz espera al final del turno para hablar."""
        return bool(self._agente.acciones_pedidas(texto))

    @property
    def ocupada(self) -> bool:
        return self.estado is not Estado.LISTA

    def enviar(self, texto: str, origen: Origen = Origen.ESCRITO) -> None:
        """Procesa un mensaje. Bloquea: llamarlo desde un hilo de trabajo."""
        texto = texto.strip()
        if not texto:
            return
        with self._candado:
            self._cortar.clear()
            self._agregar(Entrada(Quien.USUARIO, texto, origen))
            self._cambiar_estado(Estado.PENSANDO)
            try:
                self._agente.enviar(texto, _Adaptador(self))
            except _Cortado:
                self._cerrar_segmento()
                self._agregar(Entrada(Quien.AVISO, "Respuesta cortada."))
            except MotorNoDisponible as error:
                self._cerrar_segmento()
                self._agregar(Entrada(Quien.AVISO, str(error)))
            except Exception as error:  # la ventana no puede quedar trabada
                log.exception("Falló la charla")
                self._cerrar_segmento()
                self._agregar(Entrada(Quien.AVISO, f"Algo falló: {error}"))
            finally:
                self._cerrar_segmento()
                if self.autoguardado:
                    self._guardar()
                self._cambiar_estado(Estado.LISTA)

    def precargar(self) -> str:
        """Prepara el modelo en segundo plano. Devuelve el error, o vacío si anduvo."""
        try:
            self._agente.precargar()
        except MotorNoDisponible as error:
            return str(error)
        except Exception as error:
            log.exception("Falló la precarga")
            return f"No se pudo preparar el modelo: {error}"
        return ""

    def cortar(self) -> None:
        """Corta la respuesta en curso. Si esperaba la contraseña, la cancela."""
        self._cortar.set()
        if self.estado is Estado.ESPERANDO_CONTRASENA:
            self._puente.responder(None)

    def responder_confirmacion(self, pin: str | None) -> None:
        """Lo que se tecleó en la tarjeta, o None si se canceló."""
        self._puente.responder(pin)

    def nueva_charla(self) -> None:
        """Cece olvida lo hablado y empieza de cero. Lo no guardado se pierde."""
        with self._candado:
            self._agente.olvidar()
            self.entradas = []
            self.id = None
            self.nombre = ""
            self.sin_guardar = False

    # --- Guardar y retomar ---------------------------------------------------------

    @property
    def puede_guardar(self) -> bool:
        return self._historial is not None and self._historial.disponible

    def nombre_sugerido(self) -> str:
        """El comienzo del primer pedido, que suele decir de qué se trata."""
        if self.nombre:
            return self.nombre
        primero = next((e for e in self.entradas if e.quien is Quien.USUARIO), None)
        if primero is None:
            return "Charla nueva"
        texto = " ".join(primero.texto.split())
        return texto if len(texto) <= 40 else texto[:39].rstrip() + "…"

    def guardar(self, nombre: str | None = None) -> bool:
        """Guarda la charla en curso. Sólo cuando no está ocupada."""
        with self._candado:
            if nombre is not None and nombre.strip():
                self.nombre = nombre.strip()
            return self._guardar()

    def abrir(self, charla_id: int) -> CharlaAbierta | None:
        """Retoma una charla guardada, con su memoria. Lo no guardado se pierde."""
        if self._historial is None:
            return None
        with self._candado:
            abierta = self._historial.abrir(charla_id)
            if abierta is None:
                return None
            self._agente.restaurar(abierta.memoria)
            self.entradas = list(abierta.entradas)
            self.id = abierta.charla.id
            self.nombre = abierta.charla.nombre
            self.sin_guardar = False
            return abierta

    def listar(self) -> list[CharlaGuardada]:
        return self._historial.listar() if self._historial is not None else []

    def renombrar(self, charla_id: int, nombre: str) -> None:
        nombre = nombre.strip()
        if not nombre or self._historial is None:
            return
        self._historial.renombrar(charla_id, nombre)
        if charla_id == self.id:
            self.nombre = nombre

    def borrar(self, charla_id: int) -> None:
        """Borra una guardada. Si es la abierta, queda sin guardar (la ventana,
        además, pasa a una charla nueva)."""
        if self._historial is None:
            return
        self._historial.borrar(charla_id)
        if charla_id == self.id:
            self.id = None
            self.sin_guardar = bool(self.entradas)

    def _guardar(self) -> bool:
        if self._historial is None or not self.entradas:
            return False
        nombre = self.nombre or self.nombre_sugerido()
        charla_id = self._historial.guardar(self.id, nombre, self.entradas, self._agente.memoria())
        if charla_id is None:
            return False
        self.id, self.nombre, self.sin_guardar = charla_id, nombre, False
        return True

    def cerrar(self) -> None:
        """Al cerrar la ventana: lo que esté esperando contraseña, se cancela."""
        self._cortar.set()
        self._puente.abandonar()
        self._agente.cerrar()

    # --- Lo que avisa el agente, desde el hilo de trabajo ---------------------

    def _escribir(self, fragmento: str) -> None:
        if self._cortar.is_set():
            raise _Cortado
        if self._segmento is None:
            self._segmento = []
            self._oyente.al_empezar_respuesta()
        self._segmento.append(fragmento)
        self._oyente.al_escribir(fragmento)

    def _descartar(self) -> None:
        if self._segmento is not None:
            self._segmento = None  # no se guarda: nunca fue la respuesta
            self._oyente.al_descartar_respuesta()

    def _usar_herramienta(self, accion: str, autorizacion: Autorizacion, error: str) -> None:
        self._cerrar_segmento()
        self._agregar(Entrada(Quien.ACCION, accion, autorizacion=autorizacion.value, error=error))
        if self._cortar.is_set():
            raise _Cortado

    def _pedir_confirmacion(self, pedido: PedidoConfirmacion) -> None:
        # Sólo si hay un mensaje abierto: en el segundo intento el estado ya es
        # «esperando», y cerrar de más lo haría pasar por «pensando» y volver.
        if self._segmento is not None:
            self._cerrar_segmento()
        self._cambiar_estado(Estado.ESPERANDO_CONTRASENA)
        self._oyente.al_pedir_confirmacion(pedido)

    # --- Internos -------------------------------------------------------------

    def _cerrar_segmento(self) -> None:
        if self._segmento is None:
            if self.estado is Estado.ESPERANDO_CONTRASENA:
                self._cambiar_estado(Estado.PENSANDO)
            return
        texto = "".join(self._segmento).strip()
        self._segmento = None
        entrada = Entrada(Quien.CECE, texto)
        if texto:
            self.entradas.append(entrada)
            self.sin_guardar = True
        self._oyente.al_terminar_respuesta(entrada)

    def _agregar(self, entrada: Entrada) -> None:
        self.entradas.append(entrada)
        self.sin_guardar = True
        self._oyente.al_agregar(entrada)

    def _cambiar_estado(self, estado: Estado) -> None:
        if estado is not self.estado:
            self.estado = estado
            self._oyente.al_cambiar_estado(estado)


class _Adaptador:
    """Traduce los avisos del agente a los de la charla."""

    def __init__(self, charla: Charla) -> None:
        self._charla = charla

    def al_escribir(self, fragmento: str) -> None:
        self._charla._escribir(fragmento)  # noqa: SLF001

    def al_descartar_respuesta(self) -> None:
        self._charla._descartar()  # noqa: SLF001

    def al_avisar(self, texto: str) -> None:
        self._charla._cerrar_segmento()  # noqa: SLF001
        self._charla._agregar(Entrada(Quien.AVISO, texto))  # noqa: SLF001

    def al_usar_herramienta(
        self,
        nombre: str,
        accion: str,
        autorizacion: Autorizacion,
        resultado: str,
        error: str = "",
    ) -> None:
        self._charla._usar_herramienta(accion, autorizacion, error)  # noqa: SLF001
