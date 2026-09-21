"""Avisar en voz alta, con la voz de Daniela, que terminó la evaluación de modelos.

Todavía no hay voz en Ce.Ce (llega en la Fase 3), así que usa la de Cece
Personalizada, igual que su `scripts/comparar_voces.py`: Piper con
`es_AR-daniela-high` y su reproductor de GStreamer. Por eso se corre con el
entorno de aquel proyecto:

    uv run --project ~/Datos/CecePersonalizada python scripts/anunciar_fin.py qwen3:4b-instruct
    … --solo-generar      # arma el WAV sin reproducirlo

Si la salida de audio está silenciada, la activa sólo para el aviso y la
vuelve a silenciar al terminar.
"""

from __future__ import annotations

import argparse
import dataclasses
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from cece.core import paths
from cece.core.speech.factory import create_synthesizer, opciones_por_defecto
from cece.core.speech.synthesizer import SpeechError

VOZ = "es_AR-daniela-high"

# Cómo se dice cada pedazo del nombre de un modelo. Leído tal cual, Piper
# deletrea «qwen» y se traba con los dos puntos.
_PALABRAS = {
    "qwen": "cuen",
    "gpt": "ge pe te",
    "oss": "o ese ese",
    "llama": "llama",
    "instruct": "instruct",
    "it": "",
    "qat": "",
    "latest": "",
}
_NUMEROS = {
    "0": "cero", "1": "uno", "2": "dos", "3": "tres", "4": "cuatro",
    "5": "cinco", "6": "seis", "7": "siete", "8": "ocho", "9": "nueve",
}  # fmt: skip


def pronunciable(modelo: str) -> str:
    """«qwen3:4b-instruct» → «cuen tres, cuatro be, instruct»."""
    partes = []
    for trozo in re.split(r"[:\-_/]", modelo.lower()):
        palabras = []
        for pieza in re.findall(r"[a-z]+|\d+(?:\.\d+)?", trozo):
            if pieza in _PALABRAS:
                palabras.append(_PALABRAS[pieza])
            elif re.fullmatch(r"\d+\.\d+", pieza):
                entero, decimal = pieza.split(".")
                palabras.append(f"{_numero(entero)} punto {_numero(decimal)}")
            elif pieza.isdigit():
                palabras.append(_numero(pieza))
            elif pieza == "b":
                palabras.append("be")
            else:
                palabras.append(pieza)
        texto = " ".join(p for p in palabras if p)
        if texto:
            partes.append(texto)
    return ", ".join(partes)


def _numero(cifras: str) -> str:
    return cifras if len(cifras) > 1 else _NUMEROS[cifras]


def frase(modelo: str) -> str:
    return (
        "Tarea terminada. Tarea terminada. "
        f"El modelo predeterminado ahora es {pronunciable(modelo)}."
    )


def generar(texto: str) -> Path:
    sintetizador = create_synthesizer()
    if not sintetizador.is_voice_ready(VOZ):
        sintetizador.download_voice(VOZ)
    destino = paths.cache_dir() / "muestras-de-voz" / "fin-de-evaluacion.wav"
    destino.parent.mkdir(parents=True, exist_ok=True)
    opciones = dataclasses.replace(opciones_por_defecto(), voice=VOZ)
    sintetizador.synthesize(texto, destino, opciones)
    return destino


def _silenciada() -> bool:
    salida = subprocess.run(
        ["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], capture_output=True, text=True
    ).stdout
    return "MUTED" in salida


def _silenciar(si: bool) -> None:
    subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if si else "0"])


def reproducir(ruta: Path) -> None:
    """Espera el aviso de fin del reproductor, como `comparar_voces.py`."""
    from cece.core.audio.player import AudioPlayer

    estaba_silenciada = _silenciada()
    if estaba_silenciada:
        _silenciar(False)
    try:
        reproductor = AudioPlayer()
        termino = threading.Event()
        reproductor.set_callbacks(on_finished=termino.set, on_error=lambda _m: termino.set())
        reproductor.play(ruta)
        if not termino.wait(timeout=60):
            print("(no llegó el aviso de que terminó)")
        reproductor.stop()
        time.sleep(0.3)
    finally:
        if estaba_silenciada:
            _silenciar(True)


def main() -> int:
    analizador = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    analizador.add_argument("modelo")
    analizador.add_argument("--solo-generar", action="store_true")
    argumentos = analizador.parse_args()

    texto = frase(argumentos.modelo)
    print(texto)
    try:
        ruta = generar(texto)
    except SpeechError as error:
        print(f"No se pudo generar la voz: {error}", file=sys.stderr)
        return 1
    if argumentos.solo_generar:
        print(ruta)
    else:
        reproducir(ruta)
    return 0


if __name__ == "__main__":
    sys.exit(main())
