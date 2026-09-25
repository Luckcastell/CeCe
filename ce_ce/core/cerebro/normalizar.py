"""Llevar un pedido a una forma común, para reconocer de qué tema habla.

Las palabras clave del enrutador y los disparadores de las herramientas
estaban en voseo («cerrá», «abrí»), y el usuario también escribe en tuteo
(«cierra Spotify», «abre», «recuérdame») y con errores de tipeo («whastapp»).
El 24/09/2026 eso hizo que «cierra Spotify», «manda un whastapp» y «manda un
Gmail» terminaran como recordatorios: el modelo no recibió la herramienta
correcta y agarró la única parecida que tenía.

Esto sólo sirve para **reconocer**: al modelo le llega el texto original.
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

# Tuteo → voseo (sin tildes, como queda en minúsculas planas). Los pronombres
# pegados se conservan: «cierrala» → «cerrala», «recuerdame» → «recordame».
_TUTEO = {
    "cierra": "cerra", "abre": "abri", "sube": "subi", "pon": "pone",
    "reproduce": "reproduci", "enciende": "prende", "sigue": "segui", "vuelve": "volve",
    "pide": "pedi", "escribe": "escribi", "di": "deci", "haz": "hace", "muestra": "mostra",
    "mueve": "move", "recuerda": "recorda", "elige": "elegi", "cuenta": "conta",
    "busca": "busca", "manda": "manda", "envia": "envia", "lee": "lee",
}  # fmt: skip
_PRONOMBRES = r"(me|te|le|lo|la|nos|les|los|las|melo|mela|selo|sela)?"
_TUTEO_PATRON = re.compile(
    r"\b(" + "|".join(sorted(_TUTEO, key=len, reverse=True)) + r")" + _PRONOMBRES + r"\b"
)
# Infinitivos de los verbos que piden algo («¿podés cerrar Spotify?») → voseo.
_INFINITIVOS = {
    "cerrar": "cerra", "abrir": "abri", "subir": "subi", "bajar": "baja", "poner": "pone",
    "reproducir": "reproduci", "prender": "prende", "encender": "prende", "apagar": "apaga",
    "mandar": "manda", "enviar": "envia", "escribir": "escribi", "buscar": "busca",
    "borrar": "borra", "eliminar": "elimina", "mover": "move", "copiar": "copia",
    "crear": "crea", "leer": "lee", "pausar": "pausa", "recordar": "recorda",
    "silenciar": "silencia", "bloquear": "bloquea", "reiniciar": "reinicia",
    "suspender": "suspende", "vaciar": "vacia", "restaurar": "restaura",
    "calcular": "calcula", "agregar": "agrega", "anotar": "anota", "decir": "deci",
}  # fmt: skip
_INFINITIVOS_PATRON = re.compile(
    r"\b(" + "|".join(sorted(_INFINITIVOS, key=len, reverse=True)) + r")" + _PRONOMBRES + r"\b"
)
# Palabras que nombran un tema: con un error de tipeo («whastapp», «spotfy»)
# todavía tienen que reconocerse.
VOCABULARIO = (
    "whatsapp", "spotify", "wikipedia", "volumen", "brillo", "bluetooth", "portapapeles",
    "papelera", "calculadora", "musica", "cancion", "playlist", "pronostico", "temperatura",
    "captura", "carpeta", "archivo", "documento", "descargas", "correo", "recordatorio",
    "recordame", "clima", "dolar", "cotizacion", "terminal", "comando", "bateria",
    "pantalla", "aplicacion", "internet", "gmail",
)  # fmt: skip
_PARECIDO = 0.8
_LARGO_MINIMO = 5


def plano(texto: str) -> str:
    """Minúsculas y sin tildes."""
    descompuesto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in descompuesto if not unicodedata.combining(c))


def _corregir(palabra: str) -> str:
    if len(palabra) < _LARGO_MINIMO or palabra in VOCABULARIO:
        return palabra
    mejor = max(VOCABULARIO, key=lambda v: SequenceMatcher(None, palabra, v).ratio())
    return mejor if SequenceMatcher(None, palabra, mejor).ratio() >= _PARECIDO else palabra


def normalizar(texto: str) -> str:
    """El pedido en minúsculas, sin tildes, en voseo y con el vocabulario corregido."""
    resultado = plano(texto)
    resultado = _TUTEO_PATRON.sub(lambda m: _TUTEO[m[1]] + (m[2] or ""), resultado)
    resultado = _INFINITIVOS_PATRON.sub(lambda m: _INFINITIVOS[m[1]] + (m[2] or ""), resultado)
    return re.sub(r"[a-zñ]+", lambda m: _corregir(m[0]), resultado)
