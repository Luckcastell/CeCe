"""Que Cece hable de vos, aunque el modelo tutee (25/09/2026).

Medido en la evaluación completa del 24/09: 22 de 270 respuestas de
qwen3:4b-instruct tuteaban («En tu carpeta de Descargas tienes…», «reservas
por ti»). Pedírselo al modelo no alcanza; se corrige en código, lo mismo para
el modelo local que para Claude, antes de mostrar, leer y guardar.

Sólo las formas que no pueden ser otra cosa: «tienes», «puedes», «dime», «por
ti». Las que también son de tercera persona («revisa», «intenta», «espera»:
«él revisa») quedan como están: cambiarlas rompería más de lo que arregla.

El texto llega de a pedazos cortados en cualquier lado (la palabra «tienes»
puede venir como «tie» y «nes»): `Voseador` guarda la última palabra hasta
saber que terminó.
"""

from __future__ import annotations

import re

# tuteo → voseo, en minúsculas y con tildes. La mayúscula inicial se respeta.
_FORMAS = {
    "tienes": "tenés", "puedes": "podés", "quieres": "querés", "sabes": "sabés",
    "necesitas": "necesitás", "prefieres": "preferís", "deseas": "deseás",
    "eres": "sos", "vienes": "venís", "dices": "decís", "haces": "hacés",
    "debes": "debés", "entiendes": "entendés", "recuerdas": "recordás",
    "piensas": "pensás", "sientes": "sentís", "sueles": "solés", "vuelves": "volvés",
    "tú": "vos", "contigo": "con vos",
    "dime": "decime", "dímelo": "decímelo", "avísame": "avisame", "indícame": "indicame",
    "escríbeme": "escribime", "pídeme": "pedime", "déjame": "dejame", "cuéntame": "contame",
    "asegúrate": "asegurate", "fíjate": "fijate", "díme": "decime",
}  # fmt: skip
# «ti» sólo después de una preposición: «por ti», «para ti», «a ti».
_TI = re.compile(r"\b(por|para|a|de|en|sin|sobre|hacia|contra) ti\b", re.IGNORECASE)
_PALABRA = re.compile(r"\b(" + "|".join(sorted(_FORMAS, key=len, reverse=True)) + r")\b",
                      re.IGNORECASE)  # fmt: skip


# Emojis: el prompt los prohíbe y alguno se escapa igual («Hola, todo bien, y
# vos? 😄», evaluación del 25/09). Se leen en voz alta como su nombre. Con las
# piezas que los arman: el unidor (U+200D) y el selector de variante (U+FE0F).
_EMOJI = re.compile(
    "[\U0001f000-\U0001faff\u2600-\u27bf\u2b00-\u2bff\u200d\ufe0f\U0001f3fb-\U0001f3ff]+"
)


def a_voseo(texto: str) -> str:
    """De vos y sin emojis."""
    texto = _EMOJI.sub("", texto)
    texto = re.sub(r"[ \t]+([.,;:!?])", r"\1", texto)  # el espacio que dejó un emoji
    texto = _TI.sub(lambda m: f"{m.group(1)} vos", texto)
    return _PALABRA.sub(_cambiar, texto)


def _cambiar(encontrada: re.Match[str]) -> str:
    original = encontrada.group(0)
    nueva = _FORMAS[original.casefold()]
    if original[0].isupper():
        nueva = nueva[0].upper() + nueva[1:]
    return nueva


class Voseador:
    """El mismo cambio, sobre un texto que llega de a pedazos."""

    def __init__(self) -> None:
        self._pendiente = ""

    def agregar(self, fragmento: str) -> str:
        """Lo que ya se puede mostrar: hasta el último espacio o signo."""
        texto = self._pendiente + fragmento
        corte = max(texto.rfind(c) for c in ' \n.,;:!?¡¿()«»"')
        if corte < 0:
            self._pendiente = texto
            return ""
        # «por ti» cruza un espacio: si el pedazo termina en una preposición,
        # se espera a ver la palabra que sigue.
        listo, self._pendiente = texto[: corte + 1], texto[corte + 1 :]
        final = re.search(r"\b(por|para|a|de|en|sin|sobre|hacia|contra) $", listo, re.IGNORECASE)
        if final:
            listo, self._pendiente = (
                listo[: final.start()],
                listo[final.start() :] + self._pendiente,
            )
        return a_voseo(listo)

    def terminar(self) -> str:
        """Lo que quedó guardado, al terminar la respuesta."""
        resto, self._pendiente = self._pendiente, ""
        return a_voseo(resto)
