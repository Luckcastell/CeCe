"""Utilidades de texto compartidas.

Tanto la síntesis de voz como la traducción tienen que partir textos largos en
fragmentos manejables, y ambas quieren cortar por final de frase.
"""

from __future__ import annotations

_SENTENCE_ENDINGS = ".!?…"


def split_chunks(text: str, max_chars: int) -> list[str]:
    """Parte el texto en fragmentos de como mucho `max_chars`, cortando por frases.

    Cortar a mitad de una oración se nota: al sintetizar rompe la entonación y al
    traducir deja al motor sin el contexto de la frase. Solo se parte por
    palabras cuando una única frase ya supera el límite.
    """
    texto = " ".join(text.split())
    if not texto:
        return []
    if len(texto) <= max_chars:
        return [texto]

    fragmentos: list[str] = []
    actual = ""
    for frase in split_sentences(texto):
        if len(frase) > max_chars:
            if actual:
                fragmentos.append(actual)
                actual = ""
            fragmentos.extend(_split_words(frase, max_chars))
        elif len(actual) + len(frase) + 1 <= max_chars:
            actual = f"{actual} {frase}".strip()
        else:
            fragmentos.append(actual)
            actual = frase
    if actual:
        fragmentos.append(actual)
    return fragmentos or [texto]


def split_sentences(text: str) -> list[str]:
    """Separa en frases por los signos de final. Deliberadamente simple."""
    frases: list[str] = []
    actual = ""
    for caracter in text:
        actual += caracter
        if caracter in _SENTENCE_ENDINGS:
            frases.append(actual.strip())
            actual = ""
    if actual.strip():
        frases.append(actual.strip())
    return frases


def _split_words(text: str, max_chars: int) -> list[str]:
    partes: list[str] = []
    actual = ""
    for palabra in text.split():
        if len(actual) + len(palabra) + 1 > max_chars and actual:
            partes.append(actual)
            actual = palabra
        else:
            actual = f"{actual} {palabra}".strip()
    if actual:
        partes.append(actual)
    return partes
