#!/usr/bin/env python3
"""Mide la palabra de activación: si despierta cuando la llaman y si no lo hace de más.

La escucha continua vive de dos cosas que se contradicen: que conteste cuando le
dicen «Cece», y que no se meta cuando nadie le habla. Acá se miden las dos con
el mismo camino que usa de verdad —voz sintética → Whisper → `core/despertar`—,
sin micrófono: lo que se mide es el reconocimiento, no el cuarto.

    uv run python scripts/medir_despertar.py
    uv run python scripts/medir_despertar.py --modelo small --sin-cpu

También mide cuánta CPU cuesta tener el micrófono abierto sin decir nada, que es
lo que hace toda la tarde con la escucha continua prendida.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ce_ce.core.audio.devices import AudioDevice, DeviceKind  # noqa: E402
from ce_ce.core.despertar import PISTA_PARA_WHISPER, pedido  # noqa: E402
from ce_ce.core.dictation.models import DictationOptions  # noqa: E402
from ce_ce.core.dictation.service import DictationService  # noqa: E402
from ce_ce.core.speech.models import SpeechOptions  # noqa: E402
from ce_ce.core.speech.piper_synthesizer import PiperSynthesizer  # noqa: E402
from ce_ce.core.transcribe.factory import create_engine  # noqa: E402
from ce_ce.core.transcribe.models import TranscriptionOptions  # noqa: E402

# Cómo se la llama de verdad, incluido llamarla sin pedir nada.
LLAMADAS = (
    "Cece, ¿qué hora es?",
    "Cece, abrí la calculadora.",
    "Cece, ¿qué hay en la carpeta de Descargas?",
    "Hola Cece, creá un archivo que diga hola.",
    "Che Cece, leé el archivo notas punto txt.",
    "Cece, mandá a la papelera el archivo prueba punto txt.",
    "Cece.",
    "Cece, ¿qué día es hoy?",
)
# Lo que se habla cerca de la computadora sin hablarle a ella. Las últimas son
# las difíciles: suenan parecido al nombre.
AJENAS = (
    "¿Qué hora es?",
    "Abrí la calculadora, por favor.",
    "Le dije a mi hermana que venga el jueves.",
    "El presupuesto de la panadería quedó en veinte mil pesos.",
    "No me gusta nada cómo quedó la pared del fondo.",
    "Mañana tengo que llevar el auto al taller.",
    "La sesión de fotos quedó para el jueves.",
    "Ese queso se ve bastante seco.",
    "Hace rato que no sé nada de Cecilia.",
)
VOCES = ("es_AR-cece", "es_AR-daniela-high")


def transcribir(motor, frases, voces, carpeta, modelo):  # type: ignore[no-untyped-def]
    sintetizador = PiperSynthesizer()
    # La misma pista que usa el dictado de verdad: sin ella, Whisper no escribe
    # «Cece» y no despierta (69 % contra 100 %).
    opciones = TranscriptionOptions(model=modelo, language="es", initial_prompt=PISTA_PARA_WHISPER)
    for voz in voces:
        for indice, frase in enumerate(frases):
            audio = carpeta / f"{voz}-{indice:02}.wav"
            sintetizador.synthesize(frase, audio, SpeechOptions(voice=voz))
            yield voz, frase, motor.transcribe(audio, opciones).text.strip()


def medir_cpu(motor, modelo: str, segundos: float) -> float:  # type: ignore[no-untyped-def]
    """Porcentaje de un núcleo que se lleva escuchar sin que nadie hable."""
    servicio = DictationService(motor)
    servicio.start(
        AudioDevice("", "", "predeterminado", DeviceKind.MICROPHONE),
        DictationOptions(language="es", model=modelo),
    )
    relojes = os.sysconf("SC_CLK_TCK")

    def tiempo_de_cpu() -> float:
        campos = Path("/proc/self/stat").read_text().rsplit(") ", 1)[1].split()
        # utime y stime son el 12º y 13º campo después del nombre del proceso.
        return (int(campos[11]) + int(campos[12])) / relojes

    antes, reloj = tiempo_de_cpu(), time.monotonic()
    time.sleep(segundos)
    gastado = tiempo_de_cpu() - antes
    pasado = time.monotonic() - reloj
    servicio.stop()
    return 100 * gastado / pasado


def main() -> int:
    analizador = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    analizador.add_argument("--modelo", default="base")
    analizador.add_argument("--sin-cpu", action="store_true")
    analizador.add_argument("--segundos", type=float, default=30.0)
    argumentos = analizador.parse_args()

    carpeta = Path(tempfile.mkdtemp(prefix="ce-ce-despertar-"))
    motor = create_engine()

    print(f"Modelo de dictado: {argumentos.modelo}\n")
    print("## Cuando la llaman (tiene que despertar)\n")
    despertadas = 0
    for voz, frase, dicho in transcribir(motor, LLAMADAS, VOCES, carpeta, argumentos.modelo):
        lo_pedido = pedido(dicho)
        despertadas += lo_pedido is not None
        marca = "✓" if lo_pedido is not None else "✗"
        print(f"  {marca} [{voz}] {frase!r} → {dicho!r} → {lo_pedido!r}")
    total_llamadas = len(LLAMADAS) * len(VOCES)

    print("\n## Cuando no le hablan (no tiene que despertar)\n")
    de_mas = 0
    for voz, frase, dicho in transcribir(motor, AJENAS, VOCES, carpeta, argumentos.modelo):
        lo_pedido = pedido(dicho)
        de_mas += lo_pedido is not None
        marca = "✗" if lo_pedido is not None else "✓"
        print(f"  {marca} [{voz}] {frase!r} → {dicho!r}")
    total_ajenas = len(AJENAS) * len(VOCES)

    print(
        f"\nDespertó {despertadas}/{total_llamadas} veces que la llamaron "
        f"({despertadas / total_llamadas:.0%}) y {de_mas}/{total_ajenas} veces que no."
    )

    if not argumentos.sin_cpu:
        print(f"\nEscuchando {argumentos.segundos:.0f} s sin hablar…", flush=True)
        porcentaje = medir_cpu(motor, argumentos.modelo, argumentos.segundos)
        print(f"Tener el micrófono abierto cuesta {porcentaje:.1f} % de un núcleo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
