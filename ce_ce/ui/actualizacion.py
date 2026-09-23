"""Avisar cuando el repositorio trae una versión nueva de Ce.Ce (Fase 7).

Pedido del usuario (23/09/2026): que Cece avise. Sólo corre en la copia
instalada, mira el repositorio local con git (no sale a internet) y avisa una
vez por versión: al abrir y, como puede quedar días en segundo plano, cada
seis horas. Actualizar es correr `ce-ce --actualizar`; la versión nueva se usa
al reiniciar.
"""

from __future__ import annotations

import logging
import subprocess
import threading
from collections.abc import Callable

from gi.repository import GLib

from ce_ce.sysint import instalacion

log = logging.getLogger(__name__)

HORAS_ENTRE_MIRADAS = 6


class ControlDeActualizacion:
    def __init__(
        self,
        ofrecer: Callable[[str], None],
        al_terminar: Callable[[bool, str], None],
    ) -> None:
        # Los dos avisos llegan en el hilo de la interfaz.
        self._ofrecer = ofrecer
        self._al_terminar = al_terminar
        self._ya_ofrecida = ""
        self.actualizando = False
        if instalacion.corriendo_la_instalada():
            GLib.timeout_add_seconds(20, self._mirar_una_vez)
            GLib.timeout_add_seconds(HORAS_ENTRE_MIRADAS * 3600, self._mirar)

    def _mirar_una_vez(self) -> bool:
        self._mirar()
        return False

    def _mirar(self) -> bool:
        threading.Thread(target=self._mirar_en_segundo_plano, daemon=True).start()
        return True

    def _mirar_en_segundo_plano(self) -> None:
        try:
            novedad = instalacion.version_nueva()
        except Exception:
            log.exception("No se pudo mirar si hay una versión nueva")
            return
        if novedad and novedad != self._ya_ofrecida:
            self._ya_ofrecida = novedad
            GLib.idle_add(self._ofrecer_en_la_interfaz, novedad)

    def _ofrecer_en_la_interfaz(self, novedad: str) -> bool:
        self._ofrecer(novedad)
        return False

    def actualizar(self) -> None:
        comando = instalacion.comando_instalado()
        if comando is None or self.actualizando:
            return
        self.actualizando = True

        def correr() -> None:
            resultado = subprocess.run(
                [comando, "--actualizar"], capture_output=True, text=True, check=False
            )
            detalle = (resultado.stderr or resultado.stdout).strip().splitlines()
            GLib.idle_add(
                self._terminado, resultado.returncode == 0, detalle[-1] if detalle else ""
            )

        threading.Thread(target=correr, name="actualizar", daemon=True).start()

    def _terminado(self, bien: bool, detalle: str) -> bool:
        self.actualizando = False
        self._al_terminar(bien, detalle)
        return False
