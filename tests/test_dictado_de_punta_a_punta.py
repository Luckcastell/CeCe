"""El dictado, de la voz al texto, sin micrófono.

Probarlo con el micrófono exige hablar, así que acá habla Piper: se genera una
frase, se le da al detector de voz como si viniera del micrófono y se transcribe
lo que salga. No reemplaza probarlo con una voz de verdad —el micrófono agrega
ruido y acento que esto no tiene— pero sí comprueba que la cadena entera está
bien armada, que es lo que se rompe al tocar el código.

Necesita la voz y Whisper `base`: `uv run pytest -m modelo`. Copiado de Cece
Personalizada.
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np
import pytest

from ce_ce.core.dictation.vad import SAMPLE_RATE, SpeechSegmenter
from ce_ce.core.speech.factory import create_synthesizer, opciones_por_defecto
from ce_ce.core.transcribe.factory import create_engine
from ce_ce.core.transcribe.models import TranscriptionOptions

pytestmark = pytest.mark.modelo

FRASE = "Revisá el archivo de configuración y decime qué encontrás."


def leer_wav(ruta: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(ruta)) as archivo:
        crudo = archivo.readframes(archivo.getnframes())
        muestras = np.frombuffer(crudo, dtype=np.int16).astype(np.float32) / 32768
        return muestras, archivo.getframerate()


def a_16k(audio: np.ndarray, desde: int) -> np.ndarray:
    """Remuestreo lineal: Piper genera a 22 050 Hz y el detector trabaja a 16 000."""
    if desde == SAMPLE_RATE:
        return audio
    destino = int(len(audio) * SAMPLE_RATE / desde)
    remuestreado = np.interp(np.linspace(0, len(audio) - 1, destino), np.arange(len(audio)), audio)
    return np.asarray(remuestreado, dtype=np.float32)


@pytest.fixture(scope="module")
def frase_hablada(tmp_path_factory: pytest.TempPathFactory) -> np.ndarray:
    ruta = tmp_path_factory.mktemp("dictado") / "frase.wav"
    create_synthesizer().synthesize(FRASE, ruta, opciones_por_defecto())
    audio, frecuencia = leer_wav(ruta)
    # Silencio al final: es lo que le dice al detector que la frase terminó.
    return np.concatenate([a_16k(audio, frecuencia), np.zeros(SAMPLE_RATE, dtype=np.float32)])


def test_el_detector_corta_la_frase_al_terminar_de_hablar(frase_hablada: np.ndarray) -> None:
    segmentador = SpeechSegmenter()
    cerrados = []
    # De a bloques, como llegan del micrófono.
    for inicio in range(0, len(frase_hablada), 1600):
        cerrados.extend(segmentador.feed(frase_hablada[inicio : inicio + 1600]))

    assert len(cerrados) == 1, f"se esperaba una frase, salieron {len(cerrados)}"
    assert 2_000 < cerrados[0].duration_ms < 8_000


def test_lo_que_se_dicta_se_entiende(frase_hablada: np.ndarray, tmp_path: Path) -> None:
    segmentador = SpeechSegmenter()
    trozos = []
    for inicio in range(0, len(frase_hablada), 1600):
        trozos.extend(segmentador.feed(frase_hablada[inicio : inicio + 1600]))

    ruta = tmp_path / "fragmento.wav"
    with wave.open(str(ruta), "wb") as salida:
        salida.setnchannels(1)
        salida.setsampwidth(2)
        salida.setframerate(SAMPLE_RATE)
        salida.writeframes((np.clip(trozos[0].audio, -1, 1) * 32767).astype(np.int16).tobytes())

    resultado = create_engine().transcribe(
        ruta, TranscriptionOptions(model="base", language="es", beam_size=1)
    )
    # Con voz sintética la transcripción nunca sale exacta —Whisper está
    # entrenado con voz humana— así que se mide el parecido en vez de exigir
    # igualdad. Lo que este test protege es que la cadena esté bien armada: si
    # se rompiera, lo transcrito no se parecería en nada, no se parecería un poco.
    esperadas = set(FRASE.lower().strip(".").split())
    dichas = set(resultado.text.lower().replace(",", "").replace(".", "").split())
    parecido = len(esperadas & dichas) / len(esperadas)
    assert parecido >= 0.4, f"sólo coincidió el {parecido:.0%}: {resultado.text}"
