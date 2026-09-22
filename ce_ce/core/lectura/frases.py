"""Juntar texto en frases que se puedan leer.

Copiado de Cece Personalizada, donde junta las líneas de la pantalla de la
terminal. Acá el texto llega de otra forma —en fragmentos, como los escribe el
modelo, cortados en cualquier lado, a veces a mitad de palabra— y para eso está
`agregar_texto`. `agregar` y `LineaLeible` se conservan para no divergir del
original (PLAN.md §4).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class LineaLeible:
    """Una línea lista para leer, y si empieza un párrafo nuevo."""

    texto: str
    inicia_parrafo: bool = False


_FINALES_DE_FRASE = ".!?…:"

# Estando apurado valen también los cortes de en medio de una oración: una coma
# bien puesta corta mucho mejor que el límite de largo.
_CORTES_APURADO = _FINALES_DE_FRASE + ",;"

# Una frase muy larga sin puntuación igual hay que soltarla: si no, una lista sin
# puntos finales se quedaría esperando para siempre y no se leería nada. El valor
# también acota cuánto tarda cada pedazo en generarse: con trescientos
# caracteres, y la máquina ocupada por Cece, la síntesis tardaba más que lo que
# duraba el pedazo anterior y la lectura se oía a los tropezones.
LARGO_MAXIMO = 180

# Cuando no hay nada sonando, el primer pedazo se suelta en la primera pausa que
# aparezca, sin esperar a que la frase termine. Es lo que más baja la espera
# hasta oír la primera palabra: generar cien caracteres lleva algo más de un
# segundo y trescientos setenta, once. Del segundo pedazo en adelante ya no corre
# prisa, porque se genera mientras suena el anterior.
#
# El mínimo evita soltar un «Bueno,» suelto, y el máximo evita quedarse esperando
# una pausa que no llega.
LARGO_MINIMO_DE_ARRANQUE = 40
LARGO_DE_ARRANQUE = 180


class AcumuladorDeFrases:
    """Recibe líneas sueltas y va soltando frases completas."""

    def __init__(self, largo_maximo: int = LARGO_MAXIMO) -> None:
        self._pendiente = ""
        self._largo_maximo = largo_maximo

    @property
    def pendiente(self) -> str:
        return self._pendiente

    def agregar(self, lineas: Iterable[LineaLeible], apurado: bool = False) -> list[str]:
        """Suma líneas y devuelve las frases que ya están completas.

        Con `apurado` —o sea, cuando no hay nada sonando— el primer pedazo sale
        corto, cortado por la primera coma o punto que aparezca, para empezar a
        hablar cuanto antes.
        """
        frases: list[str] = []
        limite = LARGO_MINIMO_DE_ARRANQUE if apurado else self._largo_maximo
        for linea in lineas:
            if linea.inicia_parrafo and self._pendiente:
                # Un párrafo nuevo cierra el anterior aunque no tenga punto: es
                # el caso de las viñetas, que casi nunca lo llevan.
                frases.append(self._pendiente)
                self._pendiente = ""

            self._pendiente = f"{self._pendiente} {linea.texto}".strip()

            while self._pendiente and (
                self._pendiente[-1] in _FINALES_DE_FRASE or len(self._pendiente) >= limite
            ):
                corte = self._cortar(apurado)
                if corte is None:
                    break
                frases.append(corte)
                # El apuro dura un solo pedazo: soltado ése, ya hay algo sonando
                # y el resto conviene armarlo en frases enteras.
                apurado = False
                limite = self._largo_maximo

        return frases

    def agregar_texto(self, fragmento: str, apurado: bool = False) -> list[str]:
        """Suma un fragmento tal como lo escribe el modelo; devuelve las frases completas.

        A diferencia de `agregar`, el fragmento se pega sin espacio (puede venir
        cortado a mitad de palabra), y un final de frase cuenta sólo si ya llegó
        el espacio que lo sigue: si no, «3.5» o «notas.txt» se partirían mientras
        se escriben. Un salto de línea cierra lo pendiente, como un párrafo.
        """
        frases: list[str] = []
        for indice, parte in enumerate(fragmento.split("\n")):
            if indice > 0 and self._pendiente.strip():
                frases.append(self._pendiente.strip())
                self._pendiente = ""
                apurado = False
            self._pendiente += parte
            while (frase := self._soltar_del_flujo(apurado)) is not None:
                frases.append(frase)
                apurado = False
        return frases

    def _soltar_del_flujo(self, apurado: bool) -> str | None:
        texto = self._pendiente
        if apurado:
            posicion = _primer_corte_confirmado(
                texto, _CORTES_APURADO, LARGO_MINIMO_DE_ARRANQUE, LARGO_DE_ARRANQUE
            )
            if posicion > 0:
                return self._partir(posicion)
        posicion = _primer_corte_confirmado(texto, _FINALES_DE_FRASE, 0, len(texto))
        if 0 < posicion < self._largo_maximo:
            return self._partir(posicion)
        if len(texto) < self._largo_maximo:
            return None
        # Demasiado largo sin un final: por el último espacio antes del máximo.
        posicion = texto.rfind(" ", 0, self._largo_maximo)
        if posicion <= 0:
            return None
        return self._partir(posicion)

    def cerrar(self) -> list[str]:
        """Suelta lo que quede sin terminar. Se llama cuando dejó de escribir."""
        resto, self._pendiente = self._pendiente.strip(), ""
        return [resto] if resto else []

    def _cortar(self, apurado: bool = False) -> str | None:
        """El próximo pedazo a leer, o None si todavía conviene esperar."""
        texto = self._pendiente

        if apurado:
            posicion = _primer_corte(
                texto, _CORTES_APURADO, LARGO_MINIMO_DE_ARRANQUE, LARGO_DE_ARRANQUE
            )
            if posicion > 0:
                return self._partir(posicion)
            # Sin ninguna pausa a mano se sigue con las reglas de siempre: cortar
            # por el espacio más cercano parte el sentido —«imita a las
            # terminales» / «físicas de antes»— y se oye peor de lo que se gana.

        if texto[-1] in _FINALES_DE_FRASE and len(texto) <= self._largo_maximo:
            self._pendiente = ""
            return texto

        if len(texto) < self._largo_maximo:
            return None

        # Pasado el largo máximo hay que cortar aunque la frase siga: por el
        # último punto que entre, y si no hay ninguno, por el último espacio.
        posicion = _ultimo_final_de_frase(texto, _FINALES_DE_FRASE, self._largo_maximo)
        if posicion <= 0:
            posicion = texto.rfind(" ", 0, self._largo_maximo)
        if posicion <= 0:
            # Ni un espacio donde cortar: se suelta entero antes que callarse.
            self._pendiente = ""
            return texto
        return self._partir(posicion)

    def _partir(self, posicion: int) -> str:
        texto = self._pendiente
        self._pendiente = texto[posicion + 1 :].strip()
        return texto[: posicion + 1].strip()


def _ultimo_final_de_frase(
    texto: str, cortes: str = _FINALES_DE_FRASE, hasta: int | None = None
) -> int:
    """Posición del último punto que de verdad cierra una frase.

    Un punto sólo termina una frase si lo sigue un espacio: sin esa condición,
    «core/logging_setup.py» se parte en dos y la voz lee «logging_setup» y
    después «pe ye» como si fueran cosas distintas. Por eso se mira siempre
    sobre el texto entero, aunque la búsqueda se limite a los primeros `hasta`
    caracteres: recortarlo antes inventaría finales donde no los hay.
    """
    tope = len(texto) - 1 if hasta is None else min(hasta, len(texto) - 1)
    for posicion in range(tope, -1, -1):
        if texto[posicion] not in cortes:
            continue
        if posicion + 1 >= len(texto) or texto[posicion + 1] == " ":
            return posicion
    return -1


def _primer_corte(texto: str, cortes: str, desde: int, hasta: int) -> int:
    """La primera pausa utilizable a partir de `desde` y antes de `hasta`."""
    for posicion in range(desde, min(hasta, len(texto))):
        if texto[posicion] in cortes and texto[posicion + 1 : posicion + 2] in (" ", ""):
            return posicion
    return -1


def _primer_corte_confirmado(texto: str, cortes: str, desde: int, hasta: int) -> int:
    """Como `_primer_corte`, pero exige que el espacio que sigue ya haya llegado."""
    for posicion in range(max(desde, 0), min(hasta, len(texto) - 1)):
        if texto[posicion] in cortes and texto[posicion + 1] == " ":
            return posicion
    return -1
