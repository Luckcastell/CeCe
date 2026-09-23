"""Lo que Cece recuerda entre charlas y los recordatorios (Fase 6)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ce_ce.core.cerebro.agente import Agente
from ce_ce.core.cerebro.mensajes import LlamadaHerramienta, Mensaje, Respuesta
from ce_ce.core.herramientas.memoria import (
    HoraInvalida,
    calcular_cuando,
    decir_cuando,
    decir_cuanto_falta,
    herramientas_de_memoria,
)
from ce_ce.core.herramientas.registro import Registro
from ce_ce.core.memoria import MAXIMO_DE_RECUERDOS, Memoria, MemoriaLlena, para_el_prompt
from ce_ce.core.seguridad.guardian import Guardian, PedidoConfirmacion

AHORA = datetime(2026, 9, 22, 17, 30)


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
        return self._respuestas.pop(0)


class Confirmador:
    """Contesta las contraseñas indicadas; si le piden una más, la prueba falla."""

    def __init__(self, *respuestas: str | None) -> None:
        self._respuestas = list(respuestas)

    def pedir_pin(self, pedido: PedidoConfirmacion) -> str | None:
        return self._respuestas.pop(0)


@pytest.fixture
def memoria(tmp_path: Path) -> Memoria:
    return Memoria(tmp_path / "memoria.sqlite3")


# --- Los recuerdos ---------------------------------------------------------------------


def test_recuerda_y_sobrevive_a_cerrar(tmp_path: Path) -> None:
    ruta = tmp_path / "m.sqlite3"
    primera = Memoria(ruta)
    primera.recordar("La hermana del usuario se llama Ana.")
    primera.cerrar()
    assert [r.texto for r in Memoria(ruta).recuerdos()] == ["La hermana del usuario se llama Ana."]


def test_no_guarda_dos_veces_lo_mismo(memoria: Memoria) -> None:
    uno = memoria.recordar("El usuario toma el café sin azúcar.")
    otro = memoria.recordar("el usuario toma el café  sin azúcar.")
    assert uno.numero == otro.numero and len(memoria.recuerdos()) == 1


def test_tiene_un_tope_para_no_llenar_el_prompt(memoria: Memoria) -> None:
    for indice in range(MAXIMO_DE_RECUERDOS):
        memoria.recordar(f"Dato {indice}")
    with pytest.raises(MemoriaLlena):
        memoria.recordar("Uno más")


def test_olvidar_por_numero(memoria: Memoria) -> None:
    ana = memoria.recordar("Ana")
    memoria.recordar("Beto")
    assert memoria.olvidar(ana.numero)
    assert [r.texto for r in memoria.recuerdos()] == ["Beto"]
    assert not memoria.olvidar(ana.numero)


def test_el_prompt_lleva_cada_dato_con_su_numero(memoria: Memoria) -> None:
    assert "nada" in para_el_prompt([])
    dato = memoria.recordar("La hermana del usuario se llama Ana.")
    assert f"{dato.numero}: La hermana del usuario se llama Ana." in para_el_prompt(
        memoria.recuerdos()
    )


def test_un_archivo_que_no_se_abre_no_rompe_nada(tmp_path: Path) -> None:
    carpeta_ocupada = tmp_path / "no-es-carpeta"
    carpeta_ocupada.write_text("")
    rota = Memoria(carpeta_ocupada / "m.sqlite3")
    assert not rota.disponible and rota.error
    assert rota.recuerdos() == [] and rota.pendientes() == []


# --- Cuándo avisar -----------------------------------------------------------------------


def test_minutos_desde_ahora() -> None:
    assert calcular_cuando(AHORA, minutos=30) == AHORA + timedelta(minutes=30)


def test_segundos_solos_o_sumados_a_los_minutos() -> None:
    """Pedido del usuario el 23/09/2026: el mínimo era un minuto."""
    assert calcular_cuando(AHORA, segundos=30) == AHORA + timedelta(seconds=30)
    assert calcular_cuando(AHORA, minutos=1, segundos=30) == AHORA + timedelta(seconds=90)


def test_cuanto_falta_se_dice_en_segundos_o_minutos() -> None:
    assert decir_cuanto_falta(AHORA + timedelta(seconds=30), AHORA) == "dentro de 30 segundos"
    assert decir_cuanto_falta(AHORA + timedelta(seconds=1), AHORA) == "dentro de 1 segundo"
    assert decir_cuanto_falta(AHORA + timedelta(seconds=90), AHORA) == (
        "dentro de 1 minuto y 30 segundos"
    )
    assert decir_cuanto_falta(AHORA + timedelta(minutes=20), AHORA) == "dentro de 20 minutos"
    assert decir_cuanto_falta(AHORA + timedelta(hours=3), AHORA) == "hoy a las 20:30"


@pytest.mark.parametrize(
    ("hora", "esperado"),
    [
        ("18:30", datetime(2026, 9, 22, 18, 30)),
        ("18.30", datetime(2026, 9, 22, 18, 30)),
        ("21", datetime(2026, 9, 22, 21, 0)),
        ("21 hs", datetime(2026, 9, 22, 21, 0)),
        # Una hora que hoy ya pasó es la de mañana.
        ("9:00", datetime(2026, 9, 23, 9, 0)),
    ],
)
def test_a_una_hora(hora: str, esperado: datetime) -> None:
    assert calcular_cuando(AHORA, hora=hora) == esperado


def test_manana_a_una_hora_que_hoy_todavia_no_paso() -> None:
    assert calcular_cuando(AHORA, hora="21:00", para_manana=True) == datetime(2026, 9, 23, 21)


@pytest.mark.parametrize(
    "argumentos",
    [
        {},
        {"minutos": 0},
        {"segundos": 0},
        {"minutos": 99_999},
        {"hora": "25:00"},
        {"hora": "a la tarde"},
    ],
)
def test_lo_que_no_se_entiende_se_devuelve_al_modelo(argumentos: dict[str, object]) -> None:
    with pytest.raises(HoraInvalida):
        calcular_cuando(AHORA, **argumentos)  # type: ignore[arg-type]


def test_se_dice_como_se_habla() -> None:
    assert decir_cuando(datetime(2026, 9, 22, 18, 5), AHORA) == "hoy a las 18:05"
    assert decir_cuando(datetime(2026, 9, 23, 9, 0), AHORA) == "mañana a las 9:00"
    assert decir_cuando(datetime(2026, 9, 24, 9, 0), AHORA) == "el jueves 24 a las 9:00"


# --- Los recordatorios ------------------------------------------------------------------


def test_los_vencidos_se_avisan_una_sola_vez(memoria: Memoria) -> None:
    pasado = memoria.agendar("Llamar a mamá", AHORA - timedelta(minutes=1))
    memoria.agendar("Sacar la ropa", AHORA + timedelta(hours=1))
    assert [r.texto for r in memoria.vencidos(AHORA)] == ["Llamar a mamá"]
    memoria.marcar_avisado(pasado.numero)
    assert memoria.vencidos(AHORA) == []
    assert [r.texto for r in memoria.pendientes()] == ["Sacar la ropa"]


def test_los_recordatorios_sobreviven_a_cerrar(tmp_path: Path) -> None:
    ruta = tmp_path / "m.sqlite3"
    Memoria(ruta).agendar("Llamar a mamá", AHORA)
    assert [r.texto for r in Memoria(ruta).pendientes()] == ["Llamar a mamá"]


# --- Las herramientas, con el agente de verdad ----------------------------------------------


def _agente(memoria: Memoria, motor: MotorGuionado, *pines: str | None) -> Agente:
    confirmador = Confirmador(*pines)
    return Agente(
        motor,
        Registro(herramientas_de_memoria(memoria, reloj=lambda: AHORA)),
        Guardian(confirmador, verificar=lambda escrito: escrito == "2020"),
        recuerdos=lambda: para_el_prompt(memoria.recuerdos()),
    )


def _pedir(nombre: str, **argumentos: object) -> Respuesta:
    return Respuesta("", (LlamadaHerramienta(nombre, argumentos),))


def test_recordar_no_pide_contrasena_y_el_dato_llega_al_siguiente_pedido(
    memoria: Memoria,
) -> None:
    motor = MotorGuionado(
        _pedir("recordar", dato="La hermana del usuario se llama Ana."),
        Respuesta("Listo, me acuerdo."),
        Respuesta("Se llama Ana."),
    )
    # Sin contraseñas cargadas: si la pidiera, el confirmador fallaría.
    agente = _agente(memoria, motor)
    agente.enviar("acordate de que mi hermana se llama Ana")
    agente.enviar("¿cómo se llama mi hermana?")
    sistema = motor.recibido[-1][0].contenido
    assert "La hermana del usuario se llama Ana." in sistema


def test_olvidar_pide_contrasena_y_describe_el_dato_guardado(memoria: Memoria) -> None:
    dato = memoria.recordar("La hermana del usuario se llama Ana.")
    motor = MotorGuionado(_pedir("olvidar", numero=dato.numero), Respuesta("Listo."))
    pedidos: list[str] = []

    class Anotador(Confirmador):
        def pedir_pin(self, pedido: PedidoConfirmacion) -> str | None:
            pedidos.append(pedido.accion)
            return "2020"

    agente = Agente(
        motor,
        Registro(herramientas_de_memoria(memoria, reloj=lambda: AHORA)),
        Guardian(Anotador(), verificar=lambda escrito: escrito == "2020"),
    )
    agente.enviar("olvidate de lo de mi hermana")
    assert pedidos == ["Olvidar «La hermana del usuario se llama Ana.»"]
    assert memoria.recuerdos() == []


def test_olvidar_algo_que_no_existe_no_pide_la_contrasena(memoria: Memoria) -> None:
    motor = MotorGuionado(_pedir("olvidar", numero=99), Respuesta("No tenía ese dato."))
    # Sin contraseñas: pedirla haría fallar al confirmador.
    agente = _agente(memoria, motor)
    agente.enviar("olvidate del dato 99")
    resultado = [m for m in agente.historial if m.rol == "tool"][-1].contenido
    assert "No hay ningún dato con el número 99" in resultado


def test_crear_recordatorio_lo_agenda_con_la_hora_del_codigo(memoria: Memoria) -> None:
    motor = MotorGuionado(
        _pedir("crear_recordatorio", texto="Llamar a mamá", minutos=30), Respuesta("Dale.")
    )
    _agente(memoria, motor).enviar("recordame en media hora que llame a mamá")
    (recordatorio,) = memoria.pendientes()
    assert recordatorio.texto == "Llamar a mamá"
    assert recordatorio.cuando == AHORA + timedelta(minutes=30)


def test_un_recordatorio_de_segundos(memoria: Memoria) -> None:
    motor = MotorGuionado(
        _pedir("crear_recordatorio", texto="Tomar agua", segundos=30), Respuesta("Dale.")
    )
    agente = _agente(memoria, motor)
    agente.enviar("recordame en 30 segundos que tome agua")
    (recordatorio,) = memoria.pendientes()
    assert recordatorio.cuando == AHORA + timedelta(seconds=30)
    resultado = [m for m in agente.historial if m.rol == "tool"][-1].contenido
    assert "dentro de 30 segundos" in resultado


def test_cancelar_recordatorio_pide_contrasena(memoria: Memoria) -> None:
    recordatorio = memoria.agendar("Llamar a mamá", AHORA + timedelta(hours=1))
    motor = MotorGuionado(
        _pedir("cancelar_recordatorio", numero=recordatorio.numero), Respuesta("Cancelado.")
    )
    _agente(memoria, motor, "1111", None).enviar("cancelá el recordatorio de mamá")
    # Contraseña mal y después cancelada: sigue agendado.
    assert [r.texto for r in memoria.pendientes()] == ["Llamar a mamá"]
