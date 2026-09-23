"""Cuándo despierta Cece y cuándo no."""

from __future__ import annotations

import pytest

from ce_ce.core.despertar import la_llamaron, pedido


@pytest.mark.parametrize(
    ("dicho", "esperado"),
    [
        ("Cece, ¿qué hora es?", "¿qué hora es?"),
        ("cece abrí la calculadora", "abrí la calculadora"),
        # Como lo escribe Whisper, que no conoce la palabra.
        ("Cecé, ¿qué hora es?", "¿qué hora es?"),
        ("Sese, abrí la calculadora", "abrí la calculadora"),
        ("Ce ce, ¿qué hay en Descargas?", "¿qué hay en Descargas?"),
        ("C.C. abrí Firefox", "abrí Firefox"),
        # Con un saludo antes, que es como se la llama de verdad.
        ("Hola Cece, leé el archivo notas punto txt", "leé el archivo notas punto txt"),
        ("Che Cece, apagá la música", "apagá la música"),
        # Llamarla sin pedir nada.
        ("Cece", ""),
        ("Cece.", ""),
    ],
)
def test_la_llaman_y_se_queda_el_pedido(dicho: str, esperado: str) -> None:
    assert pedido(dicho) == esperado


@pytest.mark.parametrize(
    "dicho",
    [
        "¿Qué hora es?",
        "abrí la calculadora",
        # El nombre en medio de una charla ajena no la despierta.
        "le dije a Cece que apagara la música",
        "ayer estuvimos con Cece en la casa de mi hermana",
        "la sesión de fotos quedó para el jueves",
        "necesito el presupuesto",
        "",
        "…",
    ],
)
def test_lo_que_no_es_una_llamada_no_la_despierta(dicho: str) -> None:
    assert not la_llamaron(dicho), pedido(dicho)
