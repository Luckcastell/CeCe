#!/usr/bin/env python3
"""Mide cuánta batería gasta cada función de Ce.Ce, con la batería de verdad.

A batería, el sistema informa la corriente y la tensión de la batería
(`/sys/class/power_supply/BAT0`): multiplicadas, son los watts que se están
sacando en ese momento. Cada escenario corre un rato y se compara con el
reposo; la diferencia es lo que cuesta esa función. También se anota cuánta
CPU se usó, el promedio de núcleos ocupados.

    uv run python scripts/medir_bateria.py                 # todo (unos 12 min)
    uv run python scripts/medir_bateria.py --solo ollama   # uno

Hay que correrlo **desenchufado** (enchufada, la batería no informa lo que
se gasta), con la pantalla desbloqueada y sin usar la computadora mientras
mide: todo lo que pase en la pantalla cuenta. Mientras mide, la pantalla no
se apaga (`gnome-session-inhibit`); cada medición anota el perfil de energía.
La escucha continua usa el micrófono de verdad: mejor en silencio. Nada
suena por los parlantes. No usa Claude (gastaría del plan).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ce_ce.core.audio.devices import AudioDevice, DeviceKind  # noqa: E402
from ce_ce.core.cerebro.agente import PROMPT_DE_SISTEMA  # noqa: E402
from ce_ce.core.despertar import PISTA_PARA_WHISPER  # noqa: E402
from ce_ce.core.dictation.models import DictationOptions  # noqa: E402
from ce_ce.core.dictation.service import DictationService  # noqa: E402
from ce_ce.core.speech.models import SpeechOptions  # noqa: E402
from ce_ce.core.speech.piper_synthesizer import PiperSynthesizer  # noqa: E402
from ce_ce.core.transcribe.factory import create_engine  # noqa: E402
from ce_ce.core.transcribe.models import TranscriptionOptions  # noqa: E402

BATERIA = Path("/sys/class/power_supply/BAT0")
OLLAMA = "http://127.0.0.1:11434"
MODELO = "qwen3:4b-instruct"
PREGUNTAS = (
    "Contame en un párrafo qué es la fotosíntesis.",
    "¿Qué me recomendás para ordenar la carpeta de Descargas?",
    "Explicame en pocas frases cómo funciona una heladera.",
)
FRASE = (
    "Cece, mandale un mail a Lucía diciendo que mañana llego a las diez y que "
    "lleve los apuntes de la facultad."
)


def _capacidad_wh() -> float:
    """Lo que guarda la batería hoy (no la de fábrica), en Wh."""
    try:
        carga = int((BATERIA / "charge_full").read_text())
        tension = int((BATERIA / "voltage_min_design").read_text())
    except (OSError, ValueError):
        return 38.0
    return carga * tension / 1e12 or 38.0


BATERIA_WH = _capacidad_wh()


def watts() -> float | None:
    """None si la batería no contesta en ese instante (pasa: «No such device»)."""
    try:
        corriente = int((BATERIA / "current_now").read_text())
        tension = int((BATERIA / "voltage_now").read_text())
    except (OSError, ValueError):
        return None
    return corriente * tension / 1e12


def a_bateria() -> bool:
    return (BATERIA / "status").read_text().strip() == "Discharging"


def perfil() -> str:
    """El perfil de energía (ahorro, equilibrado, rendimiento): cambia la CPU."""
    try:
        return subprocess.run(["powerprofilesctl", "get"], capture_output=True, text=True,
                              timeout=5).stdout.strip()  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return "?"


def pantalla_bloqueada() -> bool:
    try:
        salida = subprocess.run(
            ["gdbus", "call", "--session", "--dest", "org.gnome.ScreenSaver",
             "--object-path", "/org/gnome/ScreenSaver",
             "--method", "org.gnome.ScreenSaver.GetActive"],
            capture_output=True, text=True, timeout=5,
        ).stdout  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return False
    return "true" in salida


def sin_apagar_la_pantalla() -> None:
    """Se vuelve a lanzar bajo `gnome-session-inhibit`: sin tocarla, GNOME
    apaga y bloquea la pantalla a los 5 minutos, el reposo baja 1-2 W y la
    ventana ni se dibuja (pasó en la primera medición, 29/09/2026)."""
    if os.environ.get("CECE_MEDIR_INHIBIDO") or shutil.which("gnome-session-inhibit") is None:
        return
    os.environ["CECE_MEDIR_INHIBIDO"] = "1"
    os.execvp("gnome-session-inhibit", [
        "gnome-session-inhibit", "--inhibit", "idle:suspend",
        "--reason", "Ce.Ce está midiendo la batería", sys.executable, *sys.argv,
    ])  # fmt: skip


def listo_para_medir() -> str | None:
    """Por qué no se puede medir ahora, o None."""
    if not a_bateria():
        return "Hay que desenchufarla: enchufada, la batería no dice cuánto se gasta."
    if pantalla_bloqueada():
        return "La pantalla está bloqueada: desbloqueala (con la pantalla apagada no vale)."
    return None


def cpu_ocupada() -> tuple[float, float]:
    """(ocupado, total) en segundos de núcleo, de /proc/stat."""
    campos = [int(x) for x in Path("/proc/stat").read_text().split("\n")[0].split()[1:]]
    reposo = campos[3] + campos[4]
    return (sum(campos) - reposo) / 100, sum(campos) / 100


def medir(
    nombre: str, segundos: float, trabajo: Callable[[threading.Event], dict[str, Any]] | None
) -> dict[str, Any]:
    """Corre `trabajo` hasta que pasen `segundos`, muestreando la batería."""
    alto = threading.Event()
    extra: dict[str, Any] = {}

    def correr() -> None:
        if trabajo is not None:
            extra.update(trabajo(alto))

    hilo = threading.Thread(target=correr, daemon=True)
    muestras: list[float] = []
    ocupado0, _ = cpu_ocupada()
    inicio = time.monotonic()
    hilo.start()
    while time.monotonic() - inicio < segundos:
        if (ahora := watts()) is not None:
            muestras.append(ahora)
        time.sleep(0.5)
    alto.set()
    hilo.join(timeout=120)
    ocupado1, _ = cpu_ocupada()
    pasado = time.monotonic() - inicio
    # El primer segundo, la lectura todavía es la de antes.
    utiles = muestras[2:] or muestras
    resultado = {
        "nombre": nombre,
        "segundos": round(pasado, 1),
        # Sin ninguna lectura (la batería no contestó): None, no un número.
        "watts": round(sum(utiles) / len(utiles), 2) if utiles else None,
        "nucleos": round((ocupado1 - ocupado0) / pasado, 2),
        "perfil": perfil(),
        **extra,
    }
    if pantalla_bloqueada():
        resultado["ojo"] = "la pantalla se bloqueó: no vale"
    print(json.dumps(resultado, ensure_ascii=False), flush=True)
    return resultado


def _pedir(ruta: str, cuerpo: dict[str, Any], espera: float = 300) -> dict[str, Any]:
    pedido = urllib.request.Request(
        OLLAMA + ruta, json.dumps(cuerpo).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(pedido, timeout=espera) as respuesta:  # noqa: S310
        return json.load(respuesta)


def descargar_modelo() -> None:
    _pedir("/api/generate", {"model": MODELO, "keep_alive": 0})


def cargar_modelo(_alto: threading.Event) -> dict[str, Any]:
    inicio = time.monotonic()
    _pedir("/api/generate", {"model": MODELO, "keep_alive": "30m",
                             "options": {"num_ctx": 8192}})  # fmt: skip
    return {"carga_s": round(time.monotonic() - inicio, 1)}


def generar(alto: threading.Event) -> dict[str, Any]:
    """Respuestas una atrás de otra, como las de Cece (su prompt, su contexto)."""
    tokens = 0.0
    generando = 0.0
    respuestas = 0
    while not alto.is_set():
        datos = _pedir("/api/chat", {
            "model": MODELO, "stream": False, "keep_alive": "30m",
            "options": {"num_ctx": 8192, "temperature": 0.3},
            "messages": [{"role": "system", "content": PROMPT_DE_SISTEMA},
                         {"role": "user", "content": PREGUNTAS[respuestas % len(PREGUNTAS)]}],
        })  # fmt: skip
        tokens += datos.get("eval_count", 0)
        generando += datos.get("eval_duration", 0) / 1e9
        respuestas += 1
    return {
        "respuestas": respuestas,
        "tokens": int(tokens),
        "tokens_por_s": round(tokens / generando, 1) if generando else 0,
    }


def whisper(modelo: str, audio: Path) -> Callable[[threading.Event], dict[str, Any]]:
    motor = create_engine()
    opciones = TranscriptionOptions(model=modelo, language="es", initial_prompt=PISTA_PARA_WHISPER)
    motor.transcribe(audio, opciones)  # cargado antes de medir

    def trabajo(alto: threading.Event) -> dict[str, Any]:
        frases = 0
        texto = ""
        while not alto.is_set():
            texto = motor.transcribe(audio, opciones).text.strip()
            frases += 1
        return {"frases": frases, "texto": texto[:60]}

    return trabajo


def piper(carpeta: Path) -> Callable[[threading.Event], dict[str, Any]]:
    sintetizador = PiperSynthesizer()
    opciones = SpeechOptions(voice="es_AR-cece", length_scale=0.9)
    sintetizador.synthesize("Hola.", carpeta / "calentar.wav", opciones)

    def trabajo(alto: threading.Event) -> dict[str, Any]:
        audio = 0.0
        frases = 0
        while not alto.is_set():
            resultado = sintetizador.synthesize(FRASE, carpeta / "voz.wav", opciones)
            audio += getattr(resultado, "duration", 0.0) or _duracion(carpeta / "voz.wav")
            frases += 1
        return {"frases": frases, "segundos_de_audio": round(audio, 1)}

    return trabajo


def _duracion(wav: Path) -> float:
    import wave

    with wave.open(str(wav)) as archivo:
        return archivo.getnframes() / archivo.getframerate()


def escucha(modelo: str) -> Callable[[threading.Event], dict[str, Any]]:
    """El micrófono abierto, como la escucha continua, con el mismo modelo."""

    def trabajo(alto: threading.Event) -> dict[str, Any]:
        servicio = DictationService(create_engine())
        servicio.start(
            AudioDevice("", "", "predeterminado", DeviceKind.MICROPHONE),
            DictationOptions(language="es", model=modelo, initial_prompt=PISTA_PARA_WHISPER),
        )
        alto.wait()
        servicio.stop()
        return {}

    return trabajo


def escenarios(
    solo: set[str] | None = None, s: float = 50, modelo_whisper: str = "small"
) -> list[dict[str, Any]]:
    """Las mediciones, en orden, empezando y terminando en reposo. `solo`: sólo
    algunas (reposo, nucleo, ollama, whisper, piper, escucha)."""

    def toca(nombre: str) -> bool:
        return solo is None or nombre in solo

    carpeta = Path(tempfile.mkdtemp(prefix="ce-ce-bateria-"))
    resultados = []
    reposo = medir("reposo", s, None)
    resultados.append(reposo)
    if toca("nucleo"):
        # Para pasar de «núcleos ocupados» a watts: un núcleo al 100 %.
        def un_nucleo(alto: threading.Event) -> dict[str, Any]:
            while not alto.is_set():
                sum(i * i for i in range(10000))
            return {}

        resultados.append(medir("un núcleo al 100 %", s * 0.6, un_nucleo))
    if toca("ollama"):
        descargar_modelo()
        time.sleep(5)
        resultados.append(medir("ollama: cargar el modelo", 25, cargar_modelo))
        resultados.append(medir("ollama: escribiendo respuestas", s * 1.5, generar))
        time.sleep(3)
        resultados.append(medir("ollama: cargado, sin hacer nada", s * 0.6, None))
    if toca("whisper") or toca("piper"):
        PiperSynthesizer().synthesize(
            FRASE, carpeta / "frase.wav", SpeechOptions(voice="es_AR-cece")
        )
    if toca("whisper"):
        for modelo in dict.fromkeys((modelo_whisper, "base")):
            resultados.append(
                medir(f"whisper {modelo}: transcribir", s, whisper(modelo, carpeta / "frase.wav"))
            )
    if toca("piper"):
        resultados.append(medir("piper: generar la voz", s * 0.8, piper(carpeta)))
    if toca("escucha"):
        resultados.append(medir("escucha continua, en silencio", s * 1.2,
                                escucha(modelo_whisper)))  # fmt: skip
    resultados.append(medir("reposo, al final", s * 0.6, None))
    return resultados


def main() -> int:
    analizador = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    analizador.add_argument("--solo", help="reposo, ollama, whisper, piper, escucha, nucleo")
    analizador.add_argument("--segundos", type=float, default=50)
    analizador.add_argument("--whisper", default="small", help="el modelo del dictado")
    argumentos = analizador.parse_args()
    if (problema := listo_para_medir()) is not None:
        print(problema)
        return 1
    sin_apagar_la_pantalla()
    solo = set(argumentos.solo.split(",")) if argumentos.solo else None
    resultados = escenarios(solo, argumentos.segundos, argumentos.whisper)
    print("\nRESULTADOS")
    print(json.dumps(resultados, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
