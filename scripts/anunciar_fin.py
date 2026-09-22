"""Avisar en voz alta que terminó la evaluación de modelos.

Usa la voz propia de Ce.Ce —la de la configuración, `es_AR-cece` de fábrica— y
su reproductor, por la salida elegida. No depende de Cece Personalizada:

    uv run python scripts/anunciar_fin.py qwen3:4b-instruct
    … --voz es_AR-daniela-high   # otra voz (si está en ~/.local/share/ce-ce/voces)
    … --solo-generar             # arma el WAV sin reproducirlo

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

from ce_ce.core import config as configuracion
from ce_ce.core import paths
from ce_ce.core.audio.player import AudioPlayer
from ce_ce.core.speech.factory import create_synthesizer, opciones_por_defecto
from ce_ce.core.speech.synthesizer import SpeechError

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


def generar(texto: str, voz: str) -> Path:
    sintetizador = create_synthesizer()
    if not sintetizador.is_voice_ready(voz):
        sintetizador.download_voice(voz)
    destino = paths.cache_dir() / "muestras-de-voz" / "fin-de-evaluacion.wav"
    destino.parent.mkdir(parents=True, exist_ok=True)
    opciones = dataclasses.replace(opciones_por_defecto(), voice=voz)
    sintetizador.synthesize(texto, destino, opciones)
    return destino


def _silenciada() -> bool:
    salida = subprocess.run(
        ["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], capture_output=True, text=True
    ).stdout
    return "MUTED" in salida


def _silenciar(si: bool) -> None:
    subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if si else "0"])


def reproducir(ruta: Path, salida: str) -> None:
    """Espera el aviso de fin del reproductor: `is_playing` sigue en True al terminar."""
    estaba_silenciada = _silenciada()
    if estaba_silenciada:
        _silenciar(False)
    try:
        reproductor = AudioPlayer(salida)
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
    analizador.add_argument("--voz", help="por defecto, la de la configuración")
    analizador.add_argument("--solo-generar", action="store_true")
    argumentos = analizador.parse_args()

    cfg = configuracion.cargar()
    texto = frase(argumentos.modelo)
    print(texto)
    try:
        ruta = generar(texto, argumentos.voz or cfg.voz.voz)
    except SpeechError as error:
        print(f"No se pudo generar la voz: {error}", file=sys.stderr)
        return 1
    if argumentos.solo_generar:
        print(ruta)
    else:
        reproducir(ruta, cfg.audio.salida)
    return 0


if __name__ == "__main__":
    sys.exit(main())
