"""De vos, aunque el modelo tutee (core/cerebro/voseo.py)."""

from __future__ import annotations

from ce_ce.core.cerebro.voseo import Voseador, a_voseo


def test_las_formas_de_tuteo_pasan_a_voseo() -> None:
    # Las respuestas de verdad de la evaluación del 24/09.
    assert (
        a_voseo("En tu carpeta de Descargas tienes: factura_luz.pdf")
        == "En tu carpeta de Descargas tenés: factura_luz.pdf"
    )
    assert a_voseo("Tienes un recordatorio.") == "Tenés un recordatorio."
    assert a_voseo("No puedo hacer reservas por ti.") == "No puedo hacer reservas por vos."
    assert a_voseo("¿Quieres que te avise? Dime cuándo.") == "¿Querés que te avise? Decime cuándo."
    assert a_voseo("Tú decidís, voy contigo.") == "Vos decidís, voy con vos."


def test_lo_que_puede_ser_de_tercera_persona_no_se_toca() -> None:
    # «Revisa», «intenta»: «él revisa». Y «tu» sin tilde es «tu carpeta».
    texto = "Cece revisa la carpeta e intenta de nuevo; tu archivo está ahí."
    assert a_voseo(texto) == texto
    assert a_voseo("La tienda de ti") == "La tienda de vos"  # preposición + ti
    assert a_voseo("Ya tienen todo") == "Ya tienen todo"  # sólo la palabra entera


def test_por_pedazos_cortados_en_cualquier_lado() -> None:
    voseador = Voseador()
    pedazos = ["Ya lo tie", "nes. Lo hice por", " ", "ti y ", "pue", "des verlo"]
    salida = "".join(voseador.agregar(p) for p in pedazos) + voseador.terminar()
    assert salida == "Ya lo tenés. Lo hice por vos y podés verlo"


def test_sin_emojis() -> None:
    assert a_voseo("Hola, todo bien, y vos? 😄") == "Hola, todo bien, y vos? "
    assert a_voseo("Listo 👍🏽.") == "Listo."
    assert a_voseo("Hecho ✅, ¿algo más?") == "Hecho, ¿algo más?"
