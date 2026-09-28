"""El reloj de los avisos: recordatorios y batería baja (Fase 6).

Mira cada tanto, en el hilo de la interfaz, qué hay para avisar; qué decir y
cuándo lo deciden `core/avisos.py` y la memoria. Anda con la ventana escondida:
es lo que hace que un recordatorio suene aunque la hayas cerrado.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime

from gi.repository import GLib

from ce_ce.core.avisos import VigiaDeBateria, aviso_de_google_drive, texto_del_recordatorio
from ce_ce.core.config import Config
from ce_ce.core.memoria import Memoria
from ce_ce.core.vigilancia import Vigilancias
from ce_ce.sysint.energia import a_bateria, nivel_de_bateria

log = logging.getLogger(__name__)

# Cada cuánto se miran los recordatorios. Un aviso puede llegar hasta estos
# segundos tarde. Eran 15, y con recordatorios de segundos («en 30 segundos»,
# pedido el 23/09/2026) se notaba: mirar es una consulta a una tabla chica.
SEGUNDOS_ENTRE_RECORDATORIOS = 1
# Lo que se espera que termine (procesos, descargas) no necesita tanto: mirar
# la carpeta de descargas cada segundo sería gastar por gastar.
SEGUNDOS_ENTRE_VIGILANCIAS = 15
SEGUNDOS_ENTRE_MIRADAS_A_LA_BATERIA = 60
# El vencimiento semanal de Google Drive: con mirar cada media hora sobra.
SEGUNDOS_ENTRE_MIRADAS_A_GOOGLE = 30 * 60


class ControlDeAvisos:
    def __init__(
        self,
        memoria: Memoria,
        config: Config,
        al_avisar: Callable[[str], None],
        vigilancias: Vigilancias | None = None,
    ) -> None:
        self._memoria = memoria
        self._vigilancias = vigilancias
        self._al_avisar = al_avisar
        self._bateria = VigiaDeBateria(config.avisos.bateria_baja)
        self._google_en_prueba = config.google_drive.en_prueba
        self._relojes = [
            GLib.timeout_add_seconds(SEGUNDOS_ENTRE_RECORDATORIOS, self._mirar_recordatorios),
            GLib.timeout_add_seconds(SEGUNDOS_ENTRE_VIGILANCIAS, self._mirar_vigilancias),
            GLib.timeout_add_seconds(SEGUNDOS_ENTRE_MIRADAS_A_LA_BATERIA, self._mirar_bateria),
            GLib.timeout_add_seconds(SEGUNDOS_ENTRE_MIRADAS_A_GOOGLE, self._mirar_google_drive),
        ]
        # Los que se pasaron con Ce.Ce cerrada, apenas abre.
        GLib.idle_add(self._una_vez_al_abrir)

    def aplicar(self, config: Config) -> None:
        self._bateria.umbral = config.avisos.bateria_baja
        self._google_en_prueba = config.google_drive.en_prueba

    def cerrar(self) -> None:
        for reloj in self._relojes:
            GLib.source_remove(reloj)
        self._relojes = []

    def mirar_recordatorios(self, ahora: datetime | None = None) -> None:
        momento = ahora or datetime.now()
        for recordatorio in self._memoria.vencidos(momento):
            # Primero se marca: si avisar falla, no queda sonando en cada vuelta.
            self._memoria.marcar_avisado(recordatorio.numero)
            self._al_avisar(texto_del_recordatorio(recordatorio, momento))

    def mirar_vigilancias(self) -> None:
        if self._vigilancias is not None:
            for descripcion in self._vigilancias.terminadas():
                self._al_avisar(f"Terminó {descripcion}.")

    def _mirar_vigilancias(self) -> bool:
        try:
            self.mirar_vigilancias()
        except Exception:
            log.exception("Falló la revisión de lo que se espera que termine")
        return True

    def _mirar_recordatorios(self) -> bool:
        try:
            self.mirar_recordatorios()
        except Exception:
            log.exception("Falló la revisión de los recordatorios")
        return True

    def _mirar_bateria(self) -> bool:
        aviso = self._bateria.revisar(a_bateria(), nivel_de_bateria())
        if aviso:
            self._al_avisar(aviso)
        return True

    def mirar_google_drive(self, ahora: datetime | None = None) -> None:
        """Un día antes de que venza la conexión semanal (proyecto «En prueba»)."""
        if not self._google_en_prueba:
            return
        from ce_ce.sysint.google_drive import GoogleDrive

        drive = GoogleDrive()
        conectada_el = drive.pendiente_de_aviso()
        desde = datetime.fromtimestamp(conectada_el) if conectada_el is not None else None
        aviso = aviso_de_google_drive(desde, ahora or datetime.now())
        if aviso:
            drive.marcar_avisado()  # primero: si avisar falla, no insiste en cada vuelta
            self._al_avisar(aviso)

    def _mirar_google_drive(self) -> bool:
        try:
            self.mirar_google_drive()
        except Exception:
            log.exception("Falló la revisión del vencimiento de Google Drive")
        return True

    def _una_vez_al_abrir(self) -> bool:
        self._mirar_recordatorios()
        self._mirar_google_drive()
        return False
