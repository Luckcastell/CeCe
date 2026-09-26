"""La charla, el historial y el puente de la contraseña, sin ventana.

El puente se prueba con hilos de verdad: el agente espera en uno, la
«interfaz» contesta desde otro, que es exactamente lo que pasa en la ventana.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from ce_ce.core.cerebro.mensajes import LlamadaHerramienta, Mensaje, Respuesta
from ce_ce.core.cerebro.motor import MotorNoDisponible
from ce_ce.core.charla import Charla, Estado
from ce_ce.core.conversacion import Entrada, Origen, Quien
from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.core.herramientas.registro import Registro
from ce_ce.core.historial import Historial
from ce_ce.core.seguridad import pin
from ce_ce.core.seguridad.guardian import PedidoConfirmacion
from ce_ce.core.seguridad.puente import PuenteDeConfirmacion

PIN = "2020"


class MotorGuionado:
    """Cada respuesta es una lista de fragmentos de texto y, opcional, una llamada."""

    def __init__(self, *respuestas: tuple[list[str], LlamadaHerramienta | None]) -> None:
        self._respuestas = list(respuestas)
        self.recibido: list[tuple[Mensaje, ...]] = []

    def responder(
        self,
        mensajes: Sequence[Mensaje],
        herramientas: Sequence[dict[str, Any]],
        al_escribir: Callable[[str], None],
    ) -> Respuesta:
        self.recibido.append(tuple(mensajes))
        fragmentos, llamada = self._respuestas.pop(0)
        for fragmento in fragmentos:
            al_escribir(fragmento)
        return Respuesta("".join(fragmentos), (llamada,) if llamada else ())


class MotorApagado:
    def responder(self, *_: Any) -> Respuesta:
        raise MotorNoDisponible("No se pudo hablar con Ollama.")


class Oyente:
    """Anota todo, y contesta la contraseña desde otro hilo, como la ventana."""

    def __init__(self, contestar: Callable[[PedidoConfirmacion], str | None] | None = None):
        self.eventos: list[tuple[str, Any]] = []
        self.charla: Charla | None = None
        self._contestar = contestar

    def al_agregar(self, entrada: Entrada) -> None:
        self.eventos.append(("agregar", entrada))

    def al_empezar_respuesta(self) -> None:
        self.eventos.append(("empieza", None))

    def al_escribir(self, fragmento: str) -> None:
        self.eventos.append(("escribe", fragmento))

    def al_terminar_respuesta(self, entrada: Entrada) -> None:
        self.eventos.append(("termina", entrada))

    def al_descartar_respuesta(self) -> None:
        self.eventos.append(("descarta", None))

    def al_pedir_confirmacion(self, pedido: PedidoConfirmacion) -> None:
        self.eventos.append(("pide", pedido))
        assert self.charla is not None and self._contestar is not None
        respuesta = self._contestar(pedido)
        charla = self.charla
        threading.Thread(target=lambda: charla.responder_confirmacion(respuesta)).start()

    def al_cambiar_estado(self, estado: Estado) -> None:
        self.eventos.append(("estado", estado))

    def de_tipo(self, tipo: str) -> list[Any]:
        return [dato for nombre, dato in self.eventos if nombre == tipo]


class Papelera:
    def __init__(self) -> None:
        self.movidos: list[str] = []

    def mover(self, ruta: str) -> str:
        self.movidos.append(ruta)
        return "movido"


def armar(
    motor: Any,
    oyente: Oyente,
    historial: Historial | None = None,
) -> tuple[Charla, Papelera]:
    papelera = Papelera()
    registro = Registro(
        [
            Herramienta(
                nombre="mover_a_papelera",
                descripcion="",
                ejecutar=papelera.mover,
                parametros=(Parametro("ruta", "string", ""),),
                describir=lambda ruta: f"Mover {ruta} a la papelera",
            )
        ]
    )
    charla = Charla(
        motor,
        registro,
        lambda e: pin.verificar(e, pin.HASH_DE_FABRICA),
        oyente,
        historial=historial,
    )
    oyente.charla = charla
    return charla, papelera


PEDIR_PAPELERA = LlamadaHerramienta("mover_a_papelera", {"ruta": "/tmp/a"})


# --- La charla ----------------------------------------------------------------


def test_una_respuesta_simple_llega_en_fragmentos_y_se_cierra() -> None:
    oyente = Oyente()
    # Cortada en palabras enteras: una a medias («Ho» «la.») se retiene hasta
    # que termina, para pasarla a voseo (core/cerebro/voseo.py).
    charla, _ = armar(MotorGuionado((["Hola ", "otra vez."], None)), oyente)
    charla.enviar("hola")
    nombres = [n for n, _ in oyente.eventos]
    assert nombres == [
        "agregar",
        "estado",
        "empieza",
        "escribe",
        "escribe",
        "termina",
        "estado",
    ]
    assert oyente.de_tipo("agregar")[0].texto == "hola"
    assert oyente.de_tipo("termina")[0].texto == "Hola otra vez."
    assert oyente.de_tipo("estado") == [Estado.PENSANDO, Estado.LISTA]


def test_el_origen_del_mensaje_se_conserva() -> None:
    oyente = Oyente()
    charla, _ = armar(MotorGuionado((["Sí."], None)), oyente)
    charla.enviar("abrí firefox", Origen.VOZ)
    assert oyente.de_tipo("agregar")[0].origen is Origen.VOZ


def test_la_accion_parte_la_respuesta_en_dos_mensajes() -> None:
    oyente = Oyente(contestar=lambda _p: PIN)
    motor = MotorGuionado((["Voy a moverlo."], PEDIR_PAPELERA), (["Listo."], None))
    charla, papelera = armar(motor, oyente)
    charla.enviar("borrá /tmp/a")

    assert papelera.movidos == ["/tmp/a"]
    assert [e.texto for e in oyente.de_tipo("termina")] == ["Voy a moverlo.", "Listo."]
    accion = [e for e in oyente.de_tipo("agregar") if e.quien is Quien.ACCION][0]
    assert accion.texto == "Mover /tmp/a a la papelera"
    assert accion.se_hizo
    assert Estado.ESPERANDO_CONTRASENA in oyente.de_tipo("estado")
    assert oyente.de_tipo("estado")[-1] is Estado.LISTA


def test_cancelar_en_la_tarjeta_no_hace_nada() -> None:
    oyente = Oyente(contestar=lambda _p: None)
    motor = MotorGuionado(([], PEDIR_PAPELERA), (["No se hizo."], None))
    charla, papelera = armar(motor, oyente)
    charla.enviar("borrá /tmp/a")
    assert papelera.movidos == []
    accion = [e for e in oyente.de_tipo("agregar") if e.quien is Quien.ACCION][0]
    assert not accion.se_hizo and accion.autorizacion == "cancelada"


def test_una_contrasena_equivocada_se_vuelve_a_pedir() -> None:
    respuestas = iter(["1111", PIN])
    oyente = Oyente(contestar=lambda _p: next(respuestas))
    motor = MotorGuionado(([], PEDIR_PAPELERA), (["Listo."], None))
    charla, papelera = armar(motor, oyente)
    charla.enviar("borrá /tmp/a")
    pedidos = oyente.de_tipo("pide")
    assert [p.hubo_error for p in pedidos] == [False, True]
    assert papelera.movidos == ["/tmp/a"]
    # Entre un intento y otro la tarjeta no se cierra: el estado no pasa por «pensando».
    estados = oyente.de_tipo("estado")
    assert estados.count(Estado.ESPERANDO_CONTRASENA) == 1


def test_cortar_mientras_espera_la_contrasena_cancela() -> None:
    oyente = Oyente()
    motor = MotorGuionado(([], PEDIR_PAPELERA), (["nunca"], None))
    charla, papelera = armar(motor, oyente)

    def cortar_al_pedir(pedido: PedidoConfirmacion) -> None:
        oyente.eventos.append(("pide", pedido))
        threading.Thread(target=charla.cortar).start()

    oyente.al_pedir_confirmacion = cortar_al_pedir  # type: ignore[method-assign]
    charla.enviar("borrá /tmp/a")
    assert papelera.movidos == []
    avisos = [e.texto for e in oyente.de_tipo("agregar") if e.quien is Quien.AVISO]
    assert avisos == ["Respuesta cortada."]
    assert charla.estado is Estado.LISTA


def test_cortar_a_mitad_de_respuesta() -> None:
    oyente = Oyente()
    charla, _ = armar(MotorGuionado((["uno ", "dos ", "tres"], None)), oyente)
    original = oyente.al_escribir

    def cortar_despues_del_primero(fragmento: str) -> None:
        original(fragmento)
        charla.cortar()

    oyente.al_escribir = cortar_despues_del_primero  # type: ignore[method-assign]
    charla.enviar("contá")
    assert oyente.de_tipo("escribe") == ["uno "]
    assert oyente.de_tipo("termina")[0].texto == "uno"
    assert oyente.de_tipo("agregar")[-1].texto == "Respuesta cortada."


def test_con_ollama_apagado_se_avisa_y_queda_lista() -> None:
    oyente = Oyente()
    charla, _ = armar(MotorApagado(), oyente)
    charla.enviar("hola")
    avisos = [e for e in oyente.de_tipo("agregar") if e.quien is Quien.AVISO]
    assert "Ollama" in avisos[0].texto
    assert charla.estado is Estado.LISTA


def test_un_mensaje_vacio_no_hace_nada() -> None:
    oyente = Oyente()
    charla, _ = armar(MotorGuionado(), oyente)
    charla.enviar("   \n ")
    assert oyente.eventos == []


def test_cerrar_con_un_pedido_abierto_cancela_y_no_traba() -> None:
    oyente = Oyente()
    motor = MotorGuionado(([], PEDIR_PAPELERA), ([], None))
    charla, papelera = armar(motor, oyente)
    oyente.al_pedir_confirmacion = lambda _p: charla.cerrar()  # type: ignore[method-assign,assignment]
    hilo = threading.Thread(target=charla.enviar, args=("borrá",))
    hilo.start()
    hilo.join(timeout=5)
    assert not hilo.is_alive()
    assert papelera.movidos == []


# --- Guardar y retomar ------------------------------------------------------------


def test_sin_guardar_nada_se_escribe_al_disco(tmp_path: Path) -> None:
    ruta = tmp_path / "h.sqlite3"
    charla, _ = armar(MotorGuionado((["Hola."], None)), Oyente(), Historial(ruta))
    charla.enviar("hola")
    assert charla.sin_guardar
    assert Historial(ruta).listar() == []


def test_guardar_y_retomar_devuelve_la_transcripcion_y_la_memoria(tmp_path: Path) -> None:
    ruta = tmp_path / "h.sqlite3"
    oyente = Oyente(contestar=lambda _p: PIN)
    motor = MotorGuionado((["Voy."], PEDIR_PAPELERA), (["Listo."], None))
    charla, _ = armar(motor, oyente, Historial(ruta))
    charla.enviar("borrá /tmp/a", Origen.VOZ)
    assert charla.guardar("Trabajo de la tesis")
    assert not charla.sin_guardar

    # Otra ventana, otro día: la charla vuelve con lo que se habló.
    otra, _ = armar(MotorGuionado((["Sí, lo borramos recién."], None)), Oyente(), Historial(ruta))
    [guardada] = otra.listar()
    assert guardada.nombre == "Trabajo de la tesis"
    abierta = otra.abrir(guardada.id)
    assert abierta is not None
    assert [(e.quien, e.texto) for e in otra.entradas] == [
        (Quien.USUARIO, "borrá /tmp/a"),
        (Quien.CECE, "Voy."),
        (Quien.ACCION, "Mover /tmp/a a la papelera"),
        (Quien.CECE, "Listo."),
    ]
    assert otra.entradas[0].origen is Origen.VOZ
    assert otra.entradas[2].autorizacion == "concedida"
    # Y la memoria: el modelo recibe lo hablado antes, con lo viejo marcado.
    memoria = otra._agente.memoria()  # noqa: SLF001
    assert [m.rol for m in memoria] == ["user", "assistant", "tool", "assistant"]
    assert memoria[1].llamadas[0].nombre == "mover_a_papelera"


def test_lo_retomado_le_llega_al_modelo_como_pedidos_viejos(tmp_path: Path) -> None:
    ruta = tmp_path / "h.sqlite3"
    motor = MotorGuionado(
        ([], LlamadaHerramienta("mover_a_papelera", {"ruta": "/x"})), (["Ok."], None)
    )
    charla, _ = armar(motor, Oyente(contestar=lambda _p: PIN), Historial(ruta))
    charla.enviar("borrá /x")
    charla.guardar("x")
    otro_motor = MotorGuionado((["¿Qué más?"], None))
    otra, _ = armar(otro_motor, Oyente(), Historial(ruta))
    otra.abrir(otra.listar()[0].id)
    otra.enviar("¿qué hicimos?")
    herramienta = [m for m in otro_motor.recibido[0] if m.rol == "tool"][0]
    from ce_ce.core.cerebro.agente import RESULTADO_VIEJO

    assert herramienta.contenido.startswith(RESULTADO_VIEJO)


def test_guardar_de_nuevo_reescribe_la_misma_charla(tmp_path: Path) -> None:
    ruta = tmp_path / "h.sqlite3"
    motor = MotorGuionado((["Uno."], None), (["Dos."], None))
    charla, _ = armar(motor, Oyente(), Historial(ruta))
    charla.enviar("primero")
    charla.guardar()
    charla.enviar("segundo")
    assert charla.sin_guardar
    charla.guardar()
    [unica] = Historial(ruta).listar()
    assert len(Historial(ruta).abrir(unica.id).entradas) == 4  # type: ignore[union-attr]


def test_el_nombre_sugerido_sale_del_primer_pedido(tmp_path: Path) -> None:
    charla, _ = armar(MotorGuionado((["Ok."], None)), Oyente(), Historial(tmp_path / "h"))
    assert charla.nombre_sugerido() == "Charla nueva"
    charla.enviar("Armame el presupuesto del cliente de la panadería de Rosario")
    sugerido = charla.nombre_sugerido()
    assert sugerido.startswith("Armame el presupuesto") and len(sugerido) <= 40


def test_con_autoguardado_se_guarda_despues_de_cada_respuesta(tmp_path: Path) -> None:
    ruta = tmp_path / "h.sqlite3"
    motor = MotorGuionado((["Uno."], None), (["Dos."], None))
    charla, _ = armar(motor, Oyente(), Historial(ruta))
    charla.autoguardado = True
    charla.enviar("hola")
    assert not charla.sin_guardar
    charla.enviar("chau")
    [guardada] = Historial(ruta).listar()
    assert guardada.nombre == "hola"
    assert len(Historial(ruta).abrir(guardada.id).entradas) == 4  # type: ignore[union-attr]


def test_renombrar_y_borrar(tmp_path: Path) -> None:
    ruta = tmp_path / "h.sqlite3"
    charla, _ = armar(MotorGuionado((["Ok."], None)), Oyente(), Historial(ruta))
    charla.enviar("hola")
    charla.guardar()
    assert charla.id is not None
    charla.renombrar(charla.id, "  Mudanza  ")
    assert charla.nombre == "Mudanza"
    assert Historial(ruta).listar()[0].nombre == "Mudanza"
    charla.borrar(charla.id)
    assert Historial(ruta).listar() == []
    # La que estaba abierta sigue en pantalla, pero ya no está guardada.
    assert charla.id is None and charla.sin_guardar


def test_nueva_charla_olvida_todo(tmp_path: Path) -> None:
    charla, _ = armar(MotorGuionado((["Ok."], None)), Oyente(), Historial(tmp_path / "h"))
    charla.enviar("hola")
    charla.nueva_charla()
    assert charla.entradas == [] and not charla.sin_guardar and charla.id is None
    assert charla._agente.memoria() == []  # noqa: SLF001


def test_la_contrasena_no_se_guarda_en_ningun_lado(tmp_path: Path) -> None:
    ruta = tmp_path / "h.sqlite3"
    respuestas = iter(["7777", PIN])
    oyente = Oyente(contestar=lambda _p: next(respuestas))
    motor = MotorGuionado(([], PEDIR_PAPELERA), (["Listo."], None))
    charla, _ = armar(motor, oyente, Historial(ruta))
    charla.enviar("borrá /tmp/a")
    charla.guardar()
    volcado = "\n".join(sqlite3.connect(ruta).iterdump())
    assert PIN not in volcado and "7777" not in volcado


def test_las_charlas_que_se_guardaban_solas_se_borran_al_migrar(tmp_path: Path) -> None:
    ruta = tmp_path / "viejo.sqlite3"
    viejo = sqlite3.connect(ruta)
    viejo.executescript(
        "CREATE TABLE charlas (id INTEGER PRIMARY KEY, inicio TEXT NOT NULL);"
        "CREATE TABLE entradas (id INTEGER PRIMARY KEY, charla INTEGER NOT NULL,"
        " quien TEXT NOT NULL, origen TEXT NOT NULL, texto TEXT NOT NULL,"
        " momento TEXT NOT NULL, autorizacion TEXT NOT NULL DEFAULT '');"
        "INSERT INTO charlas VALUES (1, '2026-09-21T10:00:00');"
        "INSERT INTO entradas VALUES (1, 1, 'usuario', 'escrito', 'hola',"
        " '2026-09-21T10:00:00', '');"
    )
    viejo.commit()
    viejo.close()
    historial = Historial(ruta)
    assert historial.disponible and historial.listar() == []
    # Y la base migrada sirve para guardar.
    assert historial.guardar(None, "nueva", [Entrada(Quien.USUARIO, "hola")], []) is not None


def test_un_historial_que_no_se_puede_abrir_no_impide_charlar(tmp_path: Path) -> None:
    bloqueado = tmp_path / "no-escribible"
    bloqueado.write_text("soy un archivo, no una carpeta")
    historial = Historial(bloqueado / "h.sqlite3")
    assert not historial.disponible and historial.error
    oyente = Oyente()
    charla, _ = armar(MotorGuionado((["Hola."], None)), oyente, historial)
    charla.enviar("hola")
    assert oyente.de_tipo("termina")[0].texto == "Hola."
    assert not charla.puede_guardar and not charla.guardar()


# --- El puente ------------------------------------------------------------------


def test_el_puente_espera_la_respuesta_del_otro_hilo() -> None:
    pedidos: list[PedidoConfirmacion] = []
    puente = PuenteDeConfirmacion(pedidos.append)
    pedido = PedidoConfirmacion("x", "hacer x", 3)
    temporizador = threading.Timer(0.1, puente.responder, args=(PIN,))
    temporizador.start()
    assert puente.pedir_pin(pedido) == PIN
    assert pedidos == [pedido]


def test_abandonado_el_puente_todo_pedido_es_cancelado() -> None:
    puente = PuenteDeConfirmacion(lambda _p: None)
    puente.abandonar()
    assert puente.pedir_pin(PedidoConfirmacion("x", "hacer x", 3)) is None


def test_precargar_un_motor_que_no_sabe_precargar_no_falla() -> None:
    charla, _ = armar(MotorApagado(), Oyente())
    assert charla.precargar() == ""


def test_precargar_devuelve_el_error_del_motor() -> None:
    class MotorQuePrecarga(MotorApagado):
        def precargar(self, *_: Any) -> None:
            raise MotorNoDisponible("Ollama no está corriendo.")

    charla, _ = armar(MotorQuePrecarga(), Oyente())
    assert charla.precargar() == "Ollama no está corriendo."


def test_una_accion_autorizada_que_falla_no_figura_como_hecha(tmp_path: Path) -> None:
    def rota(ruta: str) -> str:
        raise OSError("entre sistemas de archivos")

    oyente = Oyente(contestar=lambda _p: PIN)
    motor = MotorGuionado(([], PEDIR_PAPELERA), (["No pude."], None))
    historial = Historial(tmp_path / "h.sqlite3")
    charla, _ = armar(motor, oyente, historial)
    charla._agente.registro._por_nombre["mover_a_papelera"] = Herramienta(  # noqa: SLF001
        nombre="mover_a_papelera",
        descripcion="",
        ejecutar=rota,
        parametros=(Parametro("ruta", "string", ""),),
    )
    charla.enviar("borrá /tmp/a")
    accion = [e for e in oyente.de_tipo("agregar") if e.quien is Quien.ACCION][0]
    assert accion.autorizacion == "concedida"
    assert not accion.se_hizo
    assert accion.motivo == "falló: entre sistemas de archivos"
    charla.guardar()
    abierta = historial.abrir(historial.listar()[0].id)
    assert abierta is not None
    guardada = [e for e in abierta.entradas if e.quien is Quien.ACCION][0]
    assert not guardada.se_hizo and guardada.error


def test_si_el_programa_insiste_la_respuesta_equivocada_se_descarta(tmp_path: Path) -> None:
    oyente = Oyente(contestar=lambda _p: PIN)
    historial = Historial(tmp_path / "h.sqlite3")
    motor = MotorGuionado(
        (["Ya estaba en la papelera."], None),  # contesta de memoria
        ([], PEDIR_PAPELERA),  # tras la insistencia, lo hace
        (["Listo."], None),
    )
    charla, papelera = armar(motor, oyente, historial)
    # La herramienta de los tests necesita sus disparadores para la insistencia.
    from ce_ce.core.herramientas.sistema import MOVER_A_PAPELERA

    herramienta = charla._agente.registro._por_nombre["mover_a_papelera"]  # noqa: SLF001
    charla._agente.registro._por_nombre["mover_a_papelera"] = replace(  # noqa: SLF001
        herramienta, disparadores=MOVER_A_PAPELERA.disparadores
    )
    charla.enviar("eliminá /tmp/a")
    assert papelera.movidos == ["/tmp/a"]
    assert ("descarta", None) in oyente.eventos
    # Lo descartado no queda en la transcripción ni en el historial.
    assert [e.texto for e in oyente.de_tipo("termina")] == ["Listo."]
    assert "Ya estaba en la papelera." not in [e.texto for e in charla.entradas]
