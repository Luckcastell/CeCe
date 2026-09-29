"""La conversión hacia y desde el formato de Ollama, sin Ollama.

El último test sí habla con el de verdad: `uv run pytest -m modelo`.
"""

from __future__ import annotations

import pytest

from ce_ce.core.cerebro.mensajes import LlamadaHerramienta, Mensaje
from ce_ce.core.cerebro.ollama import (
    FiltroDeRazonamiento,
    MotorOllama,
    a_formato_ollama,
    leer_llamadas,
    quitar_razonamiento,
)
from ce_ce.core.config import Config
from ce_ce.core.herramientas.sistema import registro_de_fabrica


def test_los_mensajes_se_convierten_con_llamadas_y_resultados() -> None:
    convertidos = a_formato_ollama(
        [
            Mensaje("user", "¿qué hora es?"),
            Mensaje("assistant", "", llamadas=(LlamadaHerramienta("hora", {}),)),
            Mensaje("tool", "las 12", herramienta="hora"),
        ]
    )
    assert convertidos == [
        {"role": "user", "content": "¿qué hora es?"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": "hora", "arguments": {}}}],
        },
        {"role": "tool", "content": "las 12", "tool_name": "hora"},
    ]


def test_argumentos_como_objeto_o_como_texto() -> None:
    llamadas = leer_llamadas(
        [
            {"function": {"name": "a", "arguments": {"x": 1}}},
            {"function": {"name": "b", "arguments": '{"y": "z"}'}},
            {"function": {"name": "c", "arguments": "no es json"}},
            {"function": {"name": "d"}},
        ]
    )
    assert llamadas == [
        LlamadaHerramienta("a", {"x": 1}),
        LlamadaHerramienta("b", {"y": "z"}),
        LlamadaHerramienta("c", {}),
        LlamadaHerramienta("d", {}),
    ]


@pytest.mark.parametrize("basura", [None, {}, "x", [{"function": {}}], [{"nada": 1}], [3]])
def test_llamadas_malformadas_se_ignoran(basura: object) -> None:
    assert leer_llamadas(basura) == []


def test_toda_herramienta_de_fabrica_se_describe_en_castellano() -> None:
    """Lo que se ve en la transcripción no puede ser el nombre técnico."""
    ejemplos = {"ruta": "Descargas", "nombre": "Firefox", "contenido": "hola", "contiene": "@"}
    for herramienta in registro_de_fabrica():
        argumentos = {p.nombre: ejemplos[p.nombre] for p in herramienta.parametros}
        assert herramienta.describir is not None, herramienta.nombre
        assert herramienta.nombre not in herramienta.describir_accion(argumentos)


def test_los_esquemas_de_fabrica_estan_bien_formados() -> None:
    for esquema in registro_de_fabrica().esquemas():
        funcion = esquema["function"]
        assert funcion["name"] and funcion["description"]
        parametros = funcion["parameters"]
        assert set(parametros["required"]) <= set(parametros["properties"])


@pytest.mark.modelo
def test_el_modelo_de_verdad_pide_la_hora() -> None:
    cfg = Config().cerebro
    motor = MotorOllama(cfg.direccion, cfg.modelo)
    respuesta = motor.responder(
        [Mensaje("user", "¿Qué hora es? Usá la herramienta.")],
        registro_de_fabrica().esquemas(),
        lambda _: None,
    )
    assert [ll.nombre for ll in respuesta.llamadas] == ["fecha_y_hora"]


def test_se_quita_el_razonamiento_que_se_cuela() -> None:
    assert quitar_razonamiento("Okay, the user wants…\n</think>\n\n¡Hola!") == "¡Hola!"
    assert quitar_razonamiento("<think>pienso</think>Hola") == "Hola"
    assert quitar_razonamiento("<think>nunca cierra") == ""
    assert quitar_razonamiento("Hola, sin razonar.") == "Hola, sin razonar."


def test_el_filtro_retiene_hasta_el_cierre() -> None:
    visto: list[str] = []
    filtro = FiltroDeRazonamiento(True, visto.append)
    for pedazo in ["Okay, the ", "user…\n</th", "ink>\n\n¡Ho", "la!"]:
        filtro.fragmento(pedazo)
    filtro.terminar()
    assert "".join(visto) == "¡Hola!"


def test_el_filtro_entrega_al_final_si_no_hubo_razonamiento() -> None:
    visto: list[str] = []
    filtro = FiltroDeRazonamiento(True, visto.append)
    filtro.fragmento("Hola")
    assert visto == []
    filtro.terminar()
    assert visto == ["Hola"]


def test_sin_razonamiento_el_filtro_no_retiene() -> None:
    visto: list[str] = []
    filtro = FiltroDeRazonamiento(False, visto.append)
    filtro.fragmento("Ho")
    assert visto == ["Ho"]
