"""Catálogo de voces.

La lista se mantiene acá en lugar de consultarla por red al abrir el panel: son
pocas, cambian muy de vez en cuando, y así la aplicación arranca sin internet.
El motor acepta igualmente cualquier clave válida de Piper.
"""

from __future__ import annotations

from ce_ce.core.speech.models import Voice

SPANISH_VOICES: list[Voice] = [
    # La propia, entrenada en Kaggle desde OpenSLR 61 en Cece Personalizada: la
    # de fábrica, elegida por el usuario. No está en el catálogo de Piper; Ce.Ce
    # tiene su copia en `paths.voces_dir()` y no depende del otro proyecto.
    # `es_AR-cece` es siempre la época más nueva (hoy la 176, desde el 25/09/2026):
    # una época nueva sólo reemplaza sus archivos.
    Voice("es_AR-cece", "Cece (Argentina)", "es_AR", "media", 61),
    Voice("es_AR-daniela-high", "Daniela (Argentina)", "es_AR", "alta", 114),
    # Tampoco está en el catálogo: se exportó de un checkpoint de la comunidad.
    Voice("es_AR-elena", "Elena (Argentina)", "es_AR", "media", 61),
    Voice("es_MX-claude-high", "Claude (México)", "es_MX", "alta", 63),
]

# Las que no se pueden bajar: si faltan, el error lo dice en vez de intentarlo.
VOCES_PROPIAS = frozenset({"es_AR-cece", "es_AR-elena"})

ENGLISH_VOICES: list[Voice] = [
    Voice("en_US-lessac-medium", "Lessac (EE. UU.)", "en_US", "media", 63),
    Voice("en_GB-alba-medium", "Alba (Reino Unido)", "en_GB", "media", 63),
]

ALL_VOICES = SPANISH_VOICES + ENGLISH_VOICES

DEFAULT_VOICE = SPANISH_VOICES[0].key


def find_voice(key: str) -> Voice | None:
    return next((voice for voice in ALL_VOICES if voice.key == key), None)


def voice_size_mb(key: str) -> int:
    """Tamaño aproximado, para poder avisar antes de descargar."""
    voice = find_voice(key)
    return voice.size_mb if voice else 0
