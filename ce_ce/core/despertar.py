"""Reconocer «Cece» al principio de lo que se dijo (Fase 5).

En escucha continua, cada frase que llega pasa por acá: si empieza llamándola,
lo que sigue es el pedido; si no, se descarta sin molestar a nadie.

Dos cuidados que vienen de cómo funciona Whisper y de cómo se habla:

- **No escribe «Cece».** No es una palabra que conozca: la escribe «sese»,
  «cecé», «ce ce», «C.C.» o «seseo». Por eso se compara con tolerancia, no por
  igualdad, y también contra dos palabras juntas.
- **Tiene que estar al principio.** Si valiera en cualquier parte, un «Cece» en
  medio de una charla ajena la despertaría. Se acepta detrás de un saludo
  corto («hola Cece», «che Cece»), que es como se la llama de verdad.
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

PALABRA = "Cece"

# Lo que se le pone delante a Whisper para que sepa que la palabra existe. Sin
# esto escribe «sese», «César» o «sí, sí» y no despierta: medido en
# `scripts/medir_despertar.py`, 69 % de aciertos sin la pista y 100 % con ella.
PISTA_PARA_WHISPER = "Hablando con Cece, la asistente. Cece, Cece."

# Lo que puede escribir Whisper cuando alguien dice «Cece». Sale de probarlo:
# con voz sintética salieron «sese», «cecé» y «ce ce».
_FORMAS = ("cece", "sese", "cese", "zeze", "cc")
# Cuánto se parece algo a una de esas formas para darlo por bueno. Más bajo
# despierta con cualquier cosa; más alto no despierta ni diciéndolo bien.
_PARECIDO_MINIMO = 0.8
# Debajo de esto no se compara con tolerancia, sólo por igualdad: «ese» se
# parece un 86 % a «cese», y «ese queso se ve…» la despertaba.
_LARGO_MINIMO_PARA_PARECERSE = 4
# Saludos que pueden ir antes del nombre.
_SALUDOS = frozenset({"hola", "che", "ey", "hey", "oye", "eh", "a", "ah", "ok", "okey"})
# Hasta qué palabra se busca el nombre: más allá ya no es una llamada.
_PALABRAS_DE_GRACIA = 3


def _plano(texto: str) -> str:
    descompuesto = unicodedata.normalize("NFKD", texto.casefold())
    sin_tildes = "".join(c for c in descompuesto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9ñ]", "", sin_tildes)


def _se_parece(palabra: str) -> bool:
    if not palabra:
        return False
    if palabra in _FORMAS:
        return True
    if len(palabra) < _LARGO_MINIMO_PARA_PARECERSE:
        return False
    return any(
        SequenceMatcher(None, palabra, forma).ratio() >= _PARECIDO_MINIMO
        for forma in _FORMAS
        if len(forma) >= _LARGO_MINIMO_PARA_PARECERSE
    )


def la_llamaron(texto: str) -> bool:
    return pedido(texto) is not None


def pedido(texto: str) -> str | None:
    """Lo que sigue al nombre, o None si no la llamaron.

    Devuelve cadena vacía si la llamaron y no dijeron nada más («Cece»): quien
    llame decide si se queda esperando el pedido.
    """
    palabras = texto.split()
    planas = [_plano(p) for p in palabras]
    for indice in range(min(_PALABRAS_DE_GRACIA, len(palabras))):
        if _se_parece(planas[indice]):
            return " ".join(palabras[indice + 1 :]).strip(" ,.;:")
        # Dos palabras juntas: «ce ce». Se prueba antes de descartar, porque
        # «ce» sola no se parece lo suficiente.
        if indice + 1 < len(palabras) and _se_parece(planas[indice] + planas[indice + 1]):
            return " ".join(palabras[indice + 2 :]).strip(" ,.;:")
        # Sólo se saltean saludos: cualquier otra palabra antes del nombre
        # quiere decir que la frase no empieza llamándola.
        if planas[indice] and planas[indice] not in _SALUDOS:
            return None
    return None
