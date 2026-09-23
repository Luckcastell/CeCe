"""Cancelación de eco, para poder cortar a Cece hablándole encima (Fase 5).

Con auriculares no hace falta: su voz no llega al micrófono. Con parlantes sí,
y sin esto Cece se cortaría sola en cuanto empezara a hablar.

PipeWire trae el módulo `echo-cancel`, que arma un par de nodos: una salida por
donde Cece habla y un micrófono «limpio» al que se le resta justamente eso. Se
levanta en un proceso aparte (`pipewire -c <conf>`), que existe sólo mientras
hace falta y se lleva sus nodos al terminar: no toca la configuración del
sistema ni necesita permisos.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import time

from ce_ce.core import paths
from ce_ce.sysint.pipewire import nodos

log = logging.getLogger(__name__)

MICROFONO_LIMPIO = "ce-ce-microfono-limpio"
SALIDA_DE_CECE = "ce-ce-salida"

_PLANTILLA = """
context.properties = {{ log.level = 0 }}
context.spa-libs = {{
    audio.convert.* = audioconvert/libspa-audioconvert
    support.*       = support/libspa-support
}}
context.modules = [
    {{ name = libpipewire-module-rt          flags = [ ifexists nofail ] }}
    {{ name = libpipewire-module-protocol-native }}
    {{ name = libpipewire-module-client-node }}
    {{ name = libpipewire-module-adapter }}
    {{ name = libpipewire-module-metadata }}
    {{ name = libpipewire-module-echo-cancel
        args = {{
            # Lo que Cece dice sale por acá y se resta de lo que entra.
            source.props = {{
                node.name        = "{microfono_limpio}"
                node.description = "Micrófono sin la voz de Cece"
            }}
            sink.props = {{
                node.name        = "{salida}"
                node.description = "Salida de Cece (con cancelación de eco)"
            }}
            {destinos}
        }}
    }}
]
"""


class EcoNoDisponible(Exception):
    """No se pudo levantar la cancelación de eco. Lleva un mensaje accionable."""


class CancelacionDeEco:
    """El proceso de PipeWire que hace la cancelación, mientras se lo necesita."""

    def __init__(self) -> None:
        self._proceso: subprocess.Popen[bytes] | None = None
        # A qué micrófono y salida apunta: si se eligen otros, hay que rearmarla.
        self.destinos: tuple[str, str] | None = None

    @property
    def encendida(self) -> bool:
        return self._proceso is not None and self._proceso.poll() is None

    def encender(self, microfono: str = "", salida: str = "") -> tuple[str, str]:
        """Levanta el par de nodos. Devuelve (micrófono limpio, salida de Cece).

        Sin micrófono o salida, usa los predeterminados del sistema.
        """
        if self.encendida:
            return MICROFONO_LIMPIO, SALIDA_DE_CECE
        if shutil.which("pipewire") is None:
            raise EcoNoDisponible("Falta el comando «pipewire»; no se puede cancelar el eco.")
        conf = paths.state_dir() / "eco.conf"
        conf.parent.mkdir(parents=True, exist_ok=True)
        conf.write_text(_configuracion(microfono, salida), encoding="utf-8")
        self._proceso = subprocess.Popen(
            ["pipewire", "-c", str(conf)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            preexec_fn=_morir_con_el_padre,  # noqa: PLW1509
        )
        # Los nodos tardan un instante en aparecer, y hasta que están nadie puede
        # hablar ni grabar por ellos: se espera a verlos. Si el proceso se muere
        # antes, se dice por qué.
        esperados = {MICROFONO_LIMPIO, SALIDA_DE_CECE}
        for _ in range(20):
            time.sleep(0.15)
            if not self.encendida or esperados <= nodos():
                break
        if not self.encendida:
            salida_de_error = b""
            if self._proceso is not None and self._proceso.stderr is not None:
                salida_de_error = self._proceso.stderr.read()
            self._proceso = None
            raise EcoNoDisponible(
                "No se pudo levantar la cancelación de eco: "
                + (salida_de_error.decode("utf-8", "replace").strip()[-200:] or "sin detalle")
            )
        self.destinos = (microfono, salida)
        log.info("Cancelación de eco encendida")
        return MICROFONO_LIMPIO, SALIDA_DE_CECE

    def apagar(self) -> None:
        self.destinos = None
        if self._proceso is None:
            return
        self._proceso.terminate()
        try:
            self._proceso.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self._proceso.kill()
        self._proceso = None
        log.info("Cancelación de eco apagada")


def _morir_con_el_padre() -> None:
    """Que el cancelador no sobreviva a Ce.Ce ni cuando Ce.Ce se cae.

    Sin esto, un cierre a lo bruto deja los nodos colgados y el sonido del
    sistema pasando por un cancelador que ya no maneja nadie.
    """
    import ctypes
    import signal

    PR_SET_PDEATHSIG = 1
    try:
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(PR_SET_PDEATHSIG, signal.SIGTERM)
    except OSError:  # pragma: no cover - sólo si no hay libc a mano
        pass


def _configuracion(microfono: str, salida: str) -> str:
    destinos = []
    if microfono:
        destinos.append(f'capture.props = {{ node.target = "{microfono}" }}')
    if salida:
        destinos.append(f'playback.props = {{ node.target = "{salida}" }}')
    return _PLANTILLA.format(
        microfono_limpio=MICROFONO_LIMPIO,
        salida=SALIDA_DE_CECE,
        destinos="\n            ".join(destinos),
    )
