#!/usr/bin/env python3
"""Mide si Cece se oye a sí misma cuando habla por los parlantes.

Con auriculares el problema no existe; con parlantes, lo que Cece dice vuelve
por el micrófono y, en escucha continua, se cortaría sola en cuanto abriera la
boca. `sysint/eco.py` levanta el par de nodos de PipeWire que le resta su propia
voz a lo que entra. Esto comprueba si alcanza, comparando dos vueltas iguales:

1. **Sin cancelación**: suena por los parlantes y escucha el micrófono de verdad.
2. **Con cancelación**: suena por la salida del cancelador y escucha el
   micrófono limpio.

De cada vuelta salen dos números: cuánto se oye (dBFS: menos es más silencio) y
—lo que de verdad importa— **si el detector de voz se despertó**, que es lo que
la haría callarse sola. Que el micrófono limpio marque 20 dB menos no sirve de
nada si el VAD igual la oye.

    uv run python scripts/medir_eco.py
    uv run python scripts/medir_eco.py --frase "…" --volumen 0.8

**Suena de verdad, dos veces.** Conviene un volumen parecido al de uso.
"""

from __future__ import annotations

import argparse
import math
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ce_ce.core.audio.devices import AudioDevice, DeviceKind  # noqa: E402
from ce_ce.core.dictation.models import DictationOptions  # noqa: E402
from ce_ce.core.dictation.service import DictationService  # noqa: E402
from ce_ce.core.speech.models import SpeechOptions  # noqa: E402
from ce_ce.core.speech.piper_synthesizer import PiperSynthesizer  # noqa: E402
from ce_ce.core.transcribe.factory import create_engine  # noqa: E402
from ce_ce.sysint.eco import CancelacionDeEco  # noqa: E402

FRASE = (
    "Hola, soy Cece. Estoy hablando por los parlantes para medir cuánto de mi "
    "voz vuelve por el micrófono."
)
# Silencio antes y después de la frase: el de después sirve de ruido de fondo.
MARGEN_S = 1.5
# pw-record arranca con un golpe que no es sonido del cuarto: se descarta.
ARRANQUE_S = 0.4


class Vuelta:
    """Una medición: se reproduce una frase y se escucha por un micrófono."""

    def __init__(self, titulo: str, microfono: str, salida: str) -> None:
        self.titulo = titulo
        self.microfono = microfono
        self.salida = salida
        self.oida_por_el_vad = 0
        self.transcripto: list[str] = []
        self.voz = -math.inf
        self.fondo = -math.inf


def rms_dbfs(ruta: Path, desde: float, hasta: float) -> float:
    import numpy as np

    with wave.open(str(ruta)) as audio:
        tasa = audio.getframerate()
        canales = audio.getnchannels()
        datos = np.frombuffer(audio.readframes(audio.getnframes()), dtype=np.int16)
    if canales > 1:
        datos = datos.reshape(-1, canales).mean(axis=1)
    trozo = datos[int(desde * tasa) : int(hasta * tasa)].astype(np.float64) / 32768.0
    if not len(trozo):
        return -math.inf
    potencia = float((trozo**2).mean())
    return 10 * math.log10(potencia) if potencia > 0 else -math.inf


def medir(vuelta: Vuelta, frase: Path, duracion: float, carpeta: Path, motor) -> None:  # type: ignore[no-untyped-def]
    """Reproduce la frase y escucha, a la vez, con el micrófono de la vuelta."""
    grabacion = carpeta / f"{vuelta.titulo}.wav"
    grabador = subprocess.Popen(
        [
            "pw-record",
            "--target",
            vuelta.microfono or "@DEFAULT_SOURCE@",
            "--rate",
            "16000",
            "--channels",
            "1",
            str(grabacion),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    servicio = DictationService(motor)
    servicio.set_callbacks(
        on_speech=lambda: _sumar(vuelta),
        on_segment=lambda s: vuelta.transcripto.append(s.text.strip()),
    )
    dispositivo = AudioDevice(
        vuelta.microfono, vuelta.microfono, vuelta.titulo, DeviceKind.MICROPHONE
    )
    servicio.start(dispositivo, DictationOptions(language="es", model="base"))
    time.sleep(MARGEN_S)
    print(f"  {vuelta.titulo}: sonando…", flush=True)
    reproductor = ["pw-play", str(frase)]
    if vuelta.salida:
        reproductor = ["pw-play", "--target", vuelta.salida, str(frase)]
    subprocess.run(reproductor, check=False)
    time.sleep(MARGEN_S)
    servicio.stop()
    grabador.terminate()
    grabador.wait(timeout=5)
    # Un ratito para que termine de transcribir lo que haya agarrado.
    time.sleep(2.0)
    vuelta.voz = rms_dbfs(grabacion, MARGEN_S, MARGEN_S + duracion)
    vuelta.fondo = rms_dbfs(grabacion, MARGEN_S + duracion + 0.3, MARGEN_S + duracion + MARGEN_S)


def _sumar(vuelta: Vuelta) -> None:
    vuelta.oida_por_el_vad += 1


def main() -> int:
    analizador = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    analizador.add_argument("--frase", default=FRASE)
    analizador.add_argument("--voz", default="es_AR-cece")
    analizador.add_argument("--microfono", default="", help="node.name del micrófono de verdad")
    analizador.add_argument("--salida", default="", help="node.name de los parlantes")
    argumentos = analizador.parse_args()

    carpeta = Path(tempfile.mkdtemp(prefix="ce-ce-eco-"))
    frase = carpeta / "frase.wav"
    PiperSynthesizer().synthesize(argumentos.frase, frase, SpeechOptions(voice=argumentos.voz))
    with wave.open(str(frase)) as audio:
        duracion = audio.getnframes() / audio.getframerate()
    print(f"Frase de {duracion:.1f} s con la voz {argumentos.voz}. Dos vueltas.\n")

    motor = create_engine()
    sin_cancelar = Vuelta("sin-cancelacion", argumentos.microfono, argumentos.salida)
    medir(sin_cancelar, frase, duracion, carpeta, motor)

    eco = CancelacionDeEco()
    microfono_limpio, salida_de_cece = eco.encender(argumentos.microfono, argumentos.salida)
    con_cancelacion = Vuelta("con-cancelacion", microfono_limpio, salida_de_cece)
    try:
        medir(con_cancelacion, frase, duracion, carpeta, motor)
    finally:
        eco.apagar()

    print("\n| Vuelta | Su voz | Fondo | Sobre el fondo | ¿La oyó el VAD? |")
    print("|---|---|---|---|---|")
    for vuelta in (sin_cancelar, con_cancelacion):
        vad = f"sí, {vuelta.oida_por_el_vad} vez/veces" if vuelta.oida_por_el_vad else "no"
        print(
            f"| {vuelta.titulo} | {vuelta.voz:.1f} dBFS | {vuelta.fondo:.1f} dBFS "
            f"| {vuelta.voz - vuelta.fondo:+.1f} dB | {vad} |"
        )
    print(f"\nLa cancelación se llevó {sin_cancelar.voz - con_cancelacion.voz:.1f} dB de su voz.")
    for vuelta in (sin_cancelar, con_cancelacion):
        if vuelta.transcripto:
            print(f"  {vuelta.titulo} transcribió: {' / '.join(vuelta.transcripto)}")
    print(f"\nAudios en {carpeta}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
