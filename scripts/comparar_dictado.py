#!/usr/bin/env python3
"""Compara los modelos de dictado (Whisper) con frases como las que se le dictan a Cece.

Las frases las dice Piper —con la voz de Cece y, si se pasa, alguna más—, así
que es voz sintética: Whisper está entrenado con voz humana, y con la propia
tiene que ir mejor. Sirve para comparar los modelos entre sí, en las mismas
condiciones, no para prometer un acierto. Se mide limpio y con ruido de fondo,
que se parece más a un micrófono de verdad.

Cada modelo corre en un proceso aparte: así la memoria que ocupa es la suya.

    uv run python scripts/comparar_dictado.py
    uv run python scripts/comparar_dictado.py --modelos tiny base --voz /ruta/otra.onnx

Los resultados quedan en `evaluaciones/dictado-<fecha>/`: un JSON con cada
transcripción y `resumen.md`.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import sys
import time
import unicodedata
import wave
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "evaluaciones" / f"dictado-{date.today().isoformat()}"

FRASES = (
    "¿Qué hora es?",
    "Abrí la calculadora.",
    "Mandá a la papelera el archivo prueba punto txt.",
    "Creá un archivo en Descargas que diga hola que tal.",
    "¿Qué hay en la carpeta de Documentos?",
    "Recordame en media hora que tengo que llamar a mamá.",
    "Poné el volumen al treinta por ciento.",
    "Eliminá la foto de la playa que está en Descargas.",
    "No apagues la computadora, solo decime qué día es.",
    "Leé el archivo notas punto txt y decime qué dice.",
    "Mañana a las nueve tengo reunión con el cliente de Rosario.",
    "Buscame el presupuesto que armé la semana pasada para la panadería "
    "y mandámelo a la papelera si ya no sirve.",
)

MODELOS = ("tiny", "base", "small", "medium")
# Ruido blanco relativo a la voz: unos 20 dB por debajo, como un ventilador cerca.
RELACION_SENAL_RUIDO_DB = 20.0


def normalizar(texto: str) -> list[str]:
    """Minúsculas, sin tildes ni puntuación: lo que importa son las palabras."""
    plano = unicodedata.normalize("NFKD", texto.casefold())
    plano = "".join(c for c in plano if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9ñ ]", " ", plano).split()


def tasa_de_error(esperado: str, obtenido: str) -> float:
    """Palabras equivocadas (sustituidas, faltantes o de más) sobre las esperadas."""
    a, b = normalizar(esperado), normalizar(obtenido)
    fila = list(range(len(b) + 1))
    for i, palabra in enumerate(a, 1):
        anterior, fila[0] = fila[0], i
        for j, otra in enumerate(b, 1):
            actual = min(fila[j] + 1, fila[j - 1] + 1, anterior + (palabra != otra))
            anterior, fila[j] = fila[j], actual
    return fila[len(b)] / max(1, len(a))


# --- Preparar el audio -------------------------------------------------------------


def generar_audios(voces: list[str], carpeta: Path) -> list[dict[str, str]]:
    import numpy as np

    from ce_ce.core.speech.models import SpeechOptions
    from ce_ce.core.speech.piper_synthesizer import PiperSynthesizer

    casos = []
    for voz in voces:
        sintetizador = PiperSynthesizer()
        if voz.endswith(".onnx"):
            # Una voz de otra carpeta, sólo para esta medición.
            from piper import PiperVoice

            sintetizador._voice = PiperVoice.load(voz)  # noqa: SLF001
            sintetizador._loaded_key = Path(voz).stem  # noqa: SLF001
            nombre = Path(voz).stem
        else:
            nombre = voz
        opciones = SpeechOptions(voice=nombre)
        rng = np.random.default_rng(0)
        for indice, frase in enumerate(FRASES):
            limpio = carpeta / f"{nombre}-{indice:02}-limpio.wav"
            sintetizador.synthesize(frase, limpio, opciones)
            ruidoso = carpeta / f"{nombre}-{indice:02}-ruido.wav"
            _con_ruido(limpio, ruidoso, rng)
            for condicion, ruta in (("limpio", limpio), ("ruido", ruidoso)):
                casos.append(
                    {"voz": nombre, "frase": frase, "condicion": condicion, "audio": str(ruta)}
                )
    return casos


def _con_ruido(origen: Path, destino: Path, rng) -> None:  # type: ignore[no-untyped-def]
    import numpy as np

    with wave.open(str(origen)) as entrada:
        parametros = entrada.getparams()
        voz = np.frombuffer(entrada.readframes(entrada.getnframes()), dtype=np.int16)
    senal = voz.astype(np.float32)
    potencia = float(np.mean(senal**2)) or 1.0
    ruido = rng.normal(0, np.sqrt(potencia / 10 ** (RELACION_SENAL_RUIDO_DB / 10)), len(senal))
    mezcla = np.clip(senal + ruido, -32768, 32767).astype(np.int16)
    with wave.open(str(destino), "wb") as salida:
        salida.setparams(parametros)
        salida.writeframes(mezcla.tobytes())


# --- Medir un modelo (en su propio proceso) ------------------------------------------


def medir_modelo(modelo: str, casos_json: str) -> dict[str, object]:
    from ce_ce.core.transcribe.factory import create_engine
    from ce_ce.core.transcribe.models import TranscriptionOptions

    casos = json.loads(Path(casos_json).read_text())
    motor = create_engine()
    # Las mismas opciones que el dictado de la ventana.
    opciones = TranscriptionOptions(model=modelo, language="es")
    antes = _memoria_mb()
    inicio = time.monotonic()
    motor.precargar(opciones)
    carga = time.monotonic() - inicio
    memoria = _memoria_mb() - antes
    resultados = []
    for caso in casos:
        inicio = time.monotonic()
        texto = motor.transcribe(Path(caso["audio"]), opciones).text.strip()
        resultados.append(
            {
                **caso,
                "texto": texto,
                "segundos": time.monotonic() - inicio,
                "error": tasa_de_error(caso["frase"], texto),
            }
        )
    return {"modelo": modelo, "carga": carga, "memoria_mb": memoria, "resultados": resultados}


def _memoria_mb() -> float:
    for linea in Path("/proc/self/status").read_text().splitlines():
        if linea.startswith("VmRSS:"):
            return int(linea.split()[1]) / 1024
    return 0.0


# --- Resumen -------------------------------------------------------------------------


def resumir(mediciones: list[dict], bateria: str) -> str:  # type: ignore[type-arg]
    lineas = [
        f"# Comparación de modelos de dictado — {date.today().isoformat()}",
        "",
        f"{len(FRASES)} frases × {len({c['voz'] for c in mediciones[0]['resultados']})} voces "
        "sintéticas × 2 condiciones (limpio y con ruido a 20 dB). "
        f"Energía: {bateria}. «Error» es la tasa de palabras equivocadas (menos es mejor).",
        "",
        "| Modelo | Error limpio | Error con ruido | Frases perfectas | Por frase (mediana) "
        "| Carga | Memoria |",
        "|---|---|---|---|---|---|---|",
    ]
    for m in mediciones:
        r = m["resultados"]
        limpio = [x["error"] for x in r if x["condicion"] == "limpio"]
        ruido = [x["error"] for x in r if x["condicion"] == "ruido"]
        perfectas = sum(x["error"] == 0 for x in r) / len(r)
        tiempo = statistics.median(x["segundos"] for x in r)
        lineas.append(
            f"| `{m['modelo']}` | {statistics.mean(limpio):.0%} | {statistics.mean(ruido):.0%} "
            f"| {perfectas:.0%} | {tiempo:.1f} s | {m['carga']:.1f} s | {m['memoria_mb']:.0f} MB |"
        )
    lineas += ["", "## Ejemplos (voz de Cece, con ruido)", ""]
    lineas.append("| Frase | " + " | ".join(f"`{m['modelo']}`" for m in mediciones) + " |")
    lineas.append("|---|" + "---|" * len(mediciones))
    for frase in FRASES[:6]:
        celdas = []
        for m in mediciones:
            caso = next(
                x
                for x in m["resultados"]
                if x["frase"] == frase and x["condicion"] == "ruido" and x["voz"] == "es_AR-cece"
            )
            celdas.append(caso["texto"].replace("|", "/"))
        lineas.append(f"| {frase} | " + " | ".join(celdas) + " |")
    return "\n".join(lineas) + "\n"


def main() -> int:
    analizador = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    analizador.add_argument("--modelos", nargs="+", default=list(MODELOS))
    analizador.add_argument(
        "--voz", action="append", default=[], help="otra voz: nombre o ruta a un .onnx"
    )
    analizador.add_argument("--medir", nargs=2, help=argparse.SUPPRESS)  # uso interno
    argumentos = analizador.parse_args()

    if argumentos.medir:
        print(json.dumps(medir_modelo(*argumentos.medir), ensure_ascii=False))
        return 0

    SALIDA.mkdir(parents=True, exist_ok=True)
    audios = SALIDA / "audios"
    audios.mkdir(exist_ok=True)
    casos = generar_audios(["es_AR-cece", *argumentos.voz], audios)
    casos_json = SALIDA / "casos.json"
    casos_json.write_text(json.dumps(casos, ensure_ascii=False))
    print(f"{len(casos)} audios generados", flush=True)

    mediciones = []
    for modelo in argumentos.modelos:
        print(f"Midiendo {modelo}…", flush=True)
        proceso = subprocess.run(
            [sys.executable, __file__, "--medir", modelo, str(casos_json)],
            capture_output=True,
            text=True,
        )
        if proceso.returncode != 0:
            print(f"  falló: {proceso.stderr.strip()[-300:]}", flush=True)
            continue
        medicion = json.loads(proceso.stdout.strip().splitlines()[-1])
        mediciones.append(medicion)
        (SALIDA / f"{modelo}.json").write_text(json.dumps(medicion, ensure_ascii=False, indent=1))

    bateria = " ".join(
        sorted({p.read_text().strip() for p in Path("/sys/class/power_supply").glob("*/status")})
    )
    resumen = resumir(mediciones, bateria)
    (SALIDA / "resumen.md").write_text(resumen, encoding="utf-8")
    print(resumen)
    return 0


if __name__ == "__main__":
    sys.exit(main())
