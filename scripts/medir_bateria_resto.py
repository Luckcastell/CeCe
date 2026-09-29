#!/usr/bin/env python3
"""Lo que no midió `medir_bateria.py`: Claude, el eco, los parlantes, internet,
Google, la ventana y los otros modelos de Whisper.

    uv run python scripts/medir_bateria_resto.py                  # todo (unos 13 min)
    uv run python scripts/medir_bateria_resto.py --solo claude,eco

Igual que el otro: desenchufada, sin usar la computadora y en silencio.
**Suena**: la voz de Cece sale por los parlantes (unos 2 minutos, al volumen
que esté), porque los parlantes son parte de lo que se mide. Claude gasta un
poco del plan (unas pocas preguntas cortas). Google e internet sólo leen.
La ventana es una de prueba, con carpetas temporales: no toca la de verdad.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import medir_bateria as mb  # noqa: E402

VENTANA_SEGUNDOS_EN_REPOSO = 30
VENTANA_SEGUNDOS_ESCRIBIENDO = 50
PREGUNTAS_A_CLAUDE = (
    "¿Qué es la fotosíntesis? Contestá en un párrafo.",
    "Dame tres ideas para ordenar la carpeta de Descargas.",
    "¿Cómo funciona una heladera? En pocas frases.",
)


def ventana_hija() -> int:
    """En un proceso aparte (carpetas temporales, GTK): la ventana abierta sin
    hacer nada y después escribiendo una respuesta larga, al ritmo del modelo
    local a batería (~6,5 tokens por segundo)."""
    import prueba_ventana as pv
    from gi.repository import GLib

    from ce_ce.core.cerebro.mensajes import Respuesta
    from ce_ce.core.config import Config
    from ce_ce.core.herramientas.registro import Registro
    from ce_ce.core.historial import Historial
    from ce_ce.ui.ventana import VentanaDeCharla

    class MotorLento:
        def responder(self, _m: Any, _h: Any, al_escribir: Any) -> Respuesta:
            palabras = (
                "Esta es una respuesta larga, escrita de a poco para medir cuánto le "
                "cuesta a la ventana mostrarla mientras llega. "
            ).split()
            fin = time.monotonic() + VENTANA_SEGUNDOS_ESCRIBIENDO + 5
            escrito = []
            while time.monotonic() < fin:
                palabra = palabras[len(escrito) % len(palabras)] + " "
                al_escribir(palabra)
                escrito.append(palabra)
                time.sleep(0.2)
            return Respuesta("".join(escrito))

    app = pv.AplicacionDePrueba(unica=False)

    def arrancar(_app: Any) -> None:
        ventana = VentanaDeCharla(
            app, Config(), motor=MotorLento(), registro=Registro([]),
            historial=Historial(Path(tempfile.mkdtemp()) / "h.sqlite3"),
            voz=pv.VozDeMentira(), dictado=pv.DictadoDeMentira(),
        )  # fmt: skip
        ventana.dictado.ventana = ventana
        ventana.present()
        print(f"VENTANA ABIERTA (CPU {time.process_time():.1f} s)", flush=True)

        def escribir() -> bool:
            print(f"VENTANA ESCRIBIENDO (CPU hasta acá {time.process_time():.1f} s)", flush=True)
            ventana.enviar("contame algo largo")
            return False

        def cerrar() -> bool:
            # Para comprobar que la respuesta llegó a la ventana.
            print(f"VENTANA CPU {time.process_time():.1f} s; estado {ventana.charla.estado}; "
                  f"{len(ventana.charla.entradas)} entradas", flush=True)  # fmt: skip
            ventana.saliendo = True
            ventana.charla.sin_guardar = False
            ventana.charla.cortar()
            app.quit()
            return False

        GLib.timeout_add_seconds(VENTANA_SEGUNDOS_EN_REPOSO + 3, escribir)
        GLib.timeout_add_seconds(VENTANA_SEGUNDOS_EN_REPOSO + VENTANA_SEGUNDOS_ESCRIBIENDO + 8,
                                 cerrar)  # fmt: skip

    app.connect("activate", arrancar)
    return app.run([])


def escenarios(solo: set[str] | None = None) -> list[dict[str, Any]]:
    """Las mediciones, en orden, empezando y terminando en reposo. `solo`: sólo
    algunas (whisper, parlantes, eco, internet, google, claude, ventana)."""

    def toca(nombre: str) -> bool:
        return solo is None or nombre in solo

    carpeta = Path(tempfile.mkdtemp(prefix="ce-ce-bateria-"))
    from ce_ce.core.speech.models import SpeechOptions
    from ce_ce.core.speech.piper_synthesizer import PiperSynthesizer

    voz = carpeta / "frase.wav"
    PiperSynthesizer().synthesize(mb.FRASE, voz, SpeechOptions(voice="es_AR-cece"))
    resultados = [mb.medir("reposo", 40, None)]

    if toca("whisper"):
        for modelo in ("tiny", "medium"):
            resultados.append(mb.medir(f"whisper {modelo}: transcribir", 45,
                                       mb.whisper(modelo, voz)))  # fmt: skip

    def hablar(destino: str = "") -> Any:
        def trabajo(alto: threading.Event) -> dict[str, Any]:
            veces = 0
            while not alto.is_set():
                orden = ["pw-play", *(["--target", destino] if destino else []), str(voz)]
                proceso = subprocess.Popen(orden)
                while proceso.poll() is None and not alto.is_set():
                    time.sleep(0.1)
                proceso.terminate()
                veces += 1
            return {"frases": veces}

        return trabajo

    if toca("parlantes"):
        # Primero a una salida muda (sólo el trabajo de la computadora), después
        # a los parlantes (suma el amplificador).
        # pactl no está (PipeWire sin pulseaudio-utils): la salida muda de la
        # receta de CLAUDE.md, y se borra por el nombre.
        subprocess.run(
            ["pw-cli", "create-node", "adapter",
             "{ factory.name=support.null-audio-sink node.name=ce-ce-medir-muda "
             "media.class=Audio/Sink object.linger=true audio.position=[FL FR] }"],
            capture_output=True,
        )  # fmt: skip
        time.sleep(1)
        try:
            resultados.append(mb.medir("voz a una salida muda", 40, hablar("ce-ce-medir-muda")))
        finally:
            subprocess.run(["pw-cli", "destroy", "ce-ce-medir-muda"], capture_output=True)
        resultados.append(mb.medir("voz por los parlantes", 40, hablar()))
        time.sleep(3)

    if toca("eco"):
        from ce_ce.core.audio.devices import AudioDevice, DeviceKind
        from ce_ce.core.despertar import PISTA_PARA_WHISPER
        from ce_ce.core.dictation.models import DictationOptions
        from ce_ce.core.dictation.service import DictationService
        from ce_ce.core.transcribe.factory import create_engine
        from ce_ce.sysint.eco import CancelacionDeEco

        eco = CancelacionDeEco()
        microfono, salida = eco.encender()
        servicio = DictationService(create_engine())
        servicio.start(
            AudioDevice(microfono, microfono, "micrófono limpio", DeviceKind.MICROPHONE),
            DictationOptions(language="es", model="small", initial_prompt=PISTA_PARA_WHISPER),
        )
        time.sleep(15)  # que Whisper termine de cargar fuera de la medición
        try:
            resultados.append(mb.medir("escucha continua con cancelación de eco", 60, None))
            resultados.append(mb.medir("escucha con eco, y Cece hablando", 45, hablar(salida)))
        finally:
            servicio.stop()
            eco.apagar()
        time.sleep(3)

    if toca("internet"):
        from ce_ce.sysint import web

        def buscar(alto: threading.Event) -> dict[str, Any]:
            pedidos = 0
            direcciones = (
                ("https://es.wikipedia.org/api/rest_v1/page/summary/Fotos%C3%ADntesis", None),
                ("https://api.open-meteo.com/v1/forecast",
                 {"latitude": "-34.6", "longitude": "-58.4", "current": "temperature_2m"}),
            )  # fmt: skip
            while not alto.is_set():
                url, parametros = direcciones[pedidos % 2]
                try:
                    web.bajar(url, parametros)
                except Exception:
                    pass
                pedidos += 1
                time.sleep(1)  # como una charla: no un pedido detrás de otro
            return {"pedidos": pedidos}

        resultados.append(mb.medir("internet: un pedido por segundo", 40, buscar))

    if toca("google"):
        from ce_ce.sysint.google_agenda import CalendarioDeGoogle

        calendario = CalendarioDeGoogle()

        def agenda(alto: threading.Event) -> dict[str, Any]:
            pedidos = 0
            while not alto.is_set():
                ahora = datetime.now().astimezone()
                try:
                    calendario.eventos(ahora, ahora + timedelta(days=7))
                except Exception as error:
                    return {"error": str(error)[:80], "pedidos": pedidos}
                pedidos += 1
                time.sleep(2)
            return {"pedidos": pedidos}

        resultados.append(mb.medir("google: «¿qué tengo esta semana?» cada 2 s", 40, agenda))

    if toca("claude"):
        from ce_ce.core.cerebro.agente import Agente
        from ce_ce.core.cerebro.claude import AgenteConClaude
        from ce_ce.core.herramientas.registro import Registro
        from ce_ce.core.seguridad.guardian import Guardian

        class SinLocal:
            def responder(self, *_a: Any) -> Any:
                raise RuntimeError("no tendría que contestar el local")

        agente = Agente(SinLocal(), Registro([]), Guardian(None, lambda _p: False))  # type: ignore[arg-type]
        claude = AgenteConClaude(agente, usar=True, modelo="sonnet")
        try:  # si Claude falla, se sigue con lo demás
            claude.precargar()
            time.sleep(5)
            resultados.append(mb.medir("claude: abierto, esperando", 40, None))

            def preguntar(alto: threading.Event) -> dict[str, Any]:
                respuestas = 0
                tiempos = []
                while not alto.is_set():
                    inicio = time.monotonic()
                    claude.enviar(PREGUNTAS_A_CLAUDE[respuestas % len(PREGUNTAS_A_CLAUDE)])
                    tiempos.append(time.monotonic() - inicio)
                    respuestas += 1
                return {"respuestas": respuestas,
                        "segundos_por_respuesta": round(sum(tiempos) / len(tiempos), 1),
                        "plan": claude.uso.decir()}  # fmt: skip

            resultados.append(mb.medir("claude: respondiendo", 45, preguntar))
        except Exception as error:
            print(f"Claude no se pudo medir: {error}", flush=True)
        finally:
            claude.cerrar()
        time.sleep(3)

    if toca("ventana"):
        hija = subprocess.Popen(
            [sys.executable, __file__, "--ventana-hija"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )  # fmt: skip
        assert hija.stdout is not None
        for linea in hija.stdout:
            if "VENTANA ABIERTA" in linea:
                break
        time.sleep(3)
        resultados.append(mb.medir("ventana abierta, sin hacer nada",
                                   VENTANA_SEGUNDOS_EN_REPOSO - 5, None))  # fmt: skip
        for linea in hija.stdout:
            if "VENTANA ESCRIBIENDO" in linea:
                break
        time.sleep(2)
        resultados.append(mb.medir("ventana mostrando una respuesta que llega",
                                   VENTANA_SEGUNDOS_ESCRIBIENDO - 5, None))  # fmt: skip
        hija.wait(timeout=60)

    resultados.append(mb.medir("reposo, al final", 30, None))
    return resultados


def main() -> int:
    analizador = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    analizador.add_argument(
        "--solo", help="whisper, parlantes, eco, internet, google, claude, ventana"
    )
    analizador.add_argument("--ventana-hija", action="store_true", help=argparse.SUPPRESS)
    # Para probar el script (enchufada, los watts no valen): tiempos cortos.
    analizador.add_argument("--probar", action="store_true", help=argparse.SUPPRESS)
    argumentos = analizador.parse_args()
    if argumentos.ventana_hija:
        return ventana_hija()

    if argumentos.probar:
        medir_de_verdad = mb.medir
        mb.medir = lambda n, s, t: medir_de_verdad(n, min(s, 6), t)  # type: ignore[assignment]
    if not argumentos.probar:
        if (problema := mb.listo_para_medir()) is not None:
            print(problema)
            return 1
        mb.sin_apagar_la_pantalla()
    solo = set(argumentos.solo.split(",")) if argumentos.solo else None
    resultados = escenarios(solo)
    print("\nRESULTADOS")
    print(json.dumps(resultados, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
