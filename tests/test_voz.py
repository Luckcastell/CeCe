"""Qué se lee en voz alta y cuándo, con un lector de mentira."""

from __future__ import annotations

from ce_ce.core.conversacion import Entrada, Quien
from ce_ce.core.lectura.frases import AcumuladorDeFrases
from ce_ce.core.seguridad.guardian import PedidoConfirmacion
from ce_ce.core.voz import AVISO_DE_CONTRASENA, VozDeCece, para_leer


class LectorDeMentira:
    def __init__(self) -> None:
        self.dicho: list[str] = []
        self.callado = 0
        self.leyendo = False

    @property
    def esta_leyendo(self) -> bool:
        return self.leyendo

    def encolar(self, texto: str) -> None:
        self.dicho.append(texto)
        self.leyendo = True

    def callar(self) -> None:
        self.callado += 1
        self.leyendo = False


def responder(voz: VozDeCece, *fragmentos: str) -> None:
    voz.al_empezar_respuesta()
    for fragmento in fragmentos:
        voz.al_escribir(fragmento)
    voz.al_terminar_respuesta(Entrada(Quien.CECE, "".join(fragmentos)))


def test_se_lee_frase_por_frase_mientras_se_escribe() -> None:
    lector = LectorDeMentira()
    voz = VozDeCece(lector)
    voz.empezar_turno(se_pidio_una_accion=False)
    voz.al_empezar_respuesta()
    voz.al_escribir("Son las 15:40. ")
    assert lector.dicho == ["Son las 15:40."]  # antes de que termine de escribir
    voz.al_escribir("¿Algo más?")
    voz.al_terminar_respuesta(Entrada(Quien.CECE, ""))
    assert lector.dicho == ["Son las 15:40.", "¿Algo más?"]


def test_si_se_pidio_una_accion_se_espera_al_final_del_turno() -> None:
    lector = LectorDeMentira()
    voz = VozDeCece(lector)
    voz.empezar_turno(se_pidio_una_accion=True)
    responder(voz, "Ya estaba en la papelera. ")
    voz.al_descartar_respuesta()  # el programa lo corrigió
    responder(voz, "Listo, ya está en la papelera.")
    assert lector.dicho == []
    voz.terminar_turno()
    assert lector.dicho == ["Listo, ya está en la papelera."]


def test_lo_descartado_sin_retener_se_corta() -> None:
    lector = LectorDeMentira()
    voz = VozDeCece(lector)
    voz.empezar_turno(se_pidio_una_accion=False)
    responder(voz, "Voy a hacerlo. ")
    antes = lector.callado
    voz.al_descartar_respuesta()
    assert lector.callado == antes + 1


def test_el_pedido_de_contrasena_se_avisa_una_vez_y_en_el_acto() -> None:
    lector = LectorDeMentira()
    voz = VozDeCece(lector)
    voz.empezar_turno(se_pidio_una_accion=True)
    voz.al_pedir_confirmacion(PedidoConfirmacion("x", "hacer x", 3))
    voz.al_pedir_confirmacion(PedidoConfirmacion("x", "hacer x", 2, hubo_error=True))
    assert lector.dicho == [AVISO_DE_CONTRASENA]
    assert (
        AVISO_DE_CONTRASENA == "Para realizar esta tarea necesito confirmación por clave escrita."
    )


def test_mandar_otro_mensaje_calla_lo_que_suena() -> None:
    lector = LectorDeMentira()
    voz = VozDeCece(lector)
    voz.empezar_turno(False)
    responder(voz, "Una respuesta larga. ")
    voz.empezar_turno(False)
    assert lector.callado >= 1 and not lector.esta_leyendo


def test_apagada_no_dice_nada() -> None:
    lector = LectorDeMentira()
    voz = VozDeCece(lector, activa=False)
    voz.empezar_turno(False)
    responder(voz, "Hola. ")
    voz.al_pedir_confirmacion(PedidoConfirmacion("x", "x", 3))
    assert lector.dicho == []


def test_sin_la_salida_elegida_se_calla_y_avisa_una_vez_por_turno() -> None:
    lector = LectorDeMentira()
    avisos: list[str] = []
    voz = VozDeCece(
        lector, salida_disponible=lambda: False, al_faltar_la_salida=lambda: avisos.append("x")
    )
    voz.empezar_turno(False)
    responder(voz, "Hola. ", "¿Cómo andás? ")
    assert lector.dicho == [] and avisos == ["x"]


def test_sin_la_salida_elegida_puede_usar_la_predeterminada() -> None:
    lector = LectorDeMentira()
    voz = VozDeCece(lector, salida_disponible=lambda: False, callar_si_falta=False)
    voz.empezar_turno(False)
    responder(voz, "Hola.")
    assert lector.dicho == ["Hola."]


def test_no_se_pronuncian_marcas_ni_emojis() -> None:
    assert para_leer("**Listo**, el archivo `notas.txt` está creado 😊") == (
        "Listo, el archivo notas.txt está creado"
    )
    assert para_leer("- uno\n- dos") == "uno dos"


# --- El acumulador con texto en fragmentos ------------------------------------------


def test_los_fragmentos_se_juntan_sin_partir_palabras_ni_numeros() -> None:
    acumulador = AcumuladorDeFrases()
    frases: list[str] = []
    for fragmento in [
        "Ho",
        "la, soy Ce",
        "ce. El archivo no",
        "tas.txt pesa 3.5 ",
        "MB. ¿Te lo le",
        "o?",
    ]:
        frases += acumulador.agregar_texto(fragmento)
    frases += acumulador.cerrar()
    assert frases == ["Hola, soy Cece.", "El archivo notas.txt pesa 3.5 MB.", "¿Te lo leo?"]


def test_apurado_suelta_el_primer_pedazo_en_la_primera_coma() -> None:
    acumulador = AcumuladorDeFrases()
    frases = acumulador.agregar_texto(
        "Bueno, te cuento que el archivo que me pediste ya está listo, y además", apurado=True
    )
    assert frases == ["Bueno, te cuento que el archivo que me pediste ya está listo,"]


def test_un_salto_de_linea_cierra_la_frase() -> None:
    acumulador = AcumuladorDeFrases()
    assert acumulador.agregar_texto("Primero sin punto\nSegundo") == ["Primero sin punto"]
    assert acumulador.cerrar() == ["Segundo"]


def test_con_el_microfono_abierto_no_habla() -> None:
    lector = LectorDeMentira()
    voz = VozDeCece(lector)
    voz.en_pausa = True
    voz.empezar_turno(False)
    responder(voz, "Hola. ")
    assert lector.dicho == []


def test_la_salida_del_cancelador_de_eco_pisa_a_la_configurada() -> None:
    """Mientras dura la cancelación, Cece habla por el nodo del cancelador."""
    from ce_ce.core.config import Config, ConfigAudio
    from ce_ce.ui.voz import ControlDeVoz

    control = ControlDeVoz.__new__(ControlDeVoz)
    control._config = Config(audio=ConfigAudio(salida="auriculares"))
    control._salida_forzada = ""
    assert control.salida_elegida == "auriculares"
    control._salida_forzada = "ce-ce-salida"
    assert control.salida_elegida == "ce-ce-salida"
    # Recién creada, el monitor todavía no la vio, y aun así se puede hablar.
    control.salidas = []
    assert control.salida_disponible()
