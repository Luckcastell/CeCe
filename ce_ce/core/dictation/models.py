"""Modelos de datos del dictado."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class DictationState(Enum):
    IDLE = "idle"
    LISTENING = "listening"
    TRANSCRIBING = "transcribing"
    STOPPING = "stopping"


# En MultiHerramientaLinux había además un modo de entrega —portapapeles o
# ydotool— porque el texto tenía que llegar a otra aplicación. Acá no hace falta:
# la terminal es la aplicación, y lo dictado se escribe en su propio pty.
@dataclass(frozen=True)
class DictationOptions:
    # `base` tarda 1,2 s por frase y `small`, 3,1 s medidos en esta máquina. Se
    # arranca con el rápido: el dictado se siente vivo y el modelo se puede
    # cambiar desde el menú sin reiniciar.
    model: str = "base"
    language: str = "es"
    # Silencio que cierra una frase. Por debajo de medio segundo corta a mitad
    # de oración; por encima de dos, la espera se hace incómoda.
    silence_ms: int = 800
    # Un fragmento más corto que esto casi siempre es un golpe de tos o un clic.
    min_speech_ms: int = 300
    # Tope de seguridad: sin esto, hablar sin pausas nunca cerraría un fragmento.
    max_segment_s: float = 20.0
    # Le enseña a Whisper una palabra que no conoce (el nombre de Cece). Propio
    # de Ce.Ce: medido en `scripts/medir_despertar.py`.
    initial_prompt: str = ""


@dataclass
class DictatedSegment:
    """Un fragmento de voz ya convertido en texto."""

    text: str
    duration_ms: int
    delivered: bool = False

    @property
    def is_empty(self) -> bool:
        return not self.text.strip()
