"""Lo que Cece recuerda entre charlas y los recordatorios que tiene que dar (Fase 6).

Dos cosas distintas en el mismo archivo SQLite (`memoria.sqlite3`):

- **Recuerdos**: datos sueltos que el usuario le pidió guardar («mi hermana se
  llama Ana»). Son de todas las charlas, no de una: cada charla guardada ya
  tiene su propio contexto de trabajo. Se le pasan al modelo en el prompt, con
  su número, y por eso hay un tope: cada dato son tokens que la CPU lee en cada
  pedido.
- **Recordatorios**: algo que avisar a una hora. Sobreviven a cerrar Ce.Ce: al
  volver a abrirla, los que se pasaron se avisan igual, diciendo que se pasaron.

Los números que ve el modelo son los identificadores de la base: estables
entre el prompt y la llamada, aunque en el medio se borre otro dato.

Se usa desde el hilo de la charla (las herramientas) y desde el de la interfaz
(la lista de Preferencias, el reloj de los avisos): todo pasa por un candado.
Un archivo que no se puede abrir no impide usar Cece: queda sin memoria y se
avisa, como con el historial.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ce_ce.core import paths

log = logging.getLogger(__name__)

# Cuántos datos puede recordar. Con 20 frases cortas son unos 300 tokens más
# por pedido: en esta CPU, alrededor de un segundo la primera vez.
MAXIMO_DE_RECUERDOS = 20
# Largo máximo de un dato: es algo para recordar, no un documento.
LARGO_MAXIMO = 300

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS recuerdos (
    id INTEGER PRIMARY KEY,
    texto TEXT NOT NULL,
    creado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS recordatorios (
    id INTEGER PRIMARY KEY,
    texto TEXT NOT NULL,
    cuando TEXT NOT NULL,
    creado TEXT NOT NULL,
    avisado INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS recordatorios_pendientes ON recordatorios(avisado, cuando);
"""


class MemoriaLlena(Exception):
    """Ya hay `MAXIMO_DE_RECUERDOS` datos: hay que olvidar alguno antes."""


class SinMemoria(Exception):
    """El archivo de la memoria no se pudo abrir."""


@dataclass(frozen=True)
class Recuerdo:
    numero: int
    texto: str
    creado: datetime


@dataclass(frozen=True)
class Recordatorio:
    numero: int
    texto: str
    cuando: datetime
    avisado: bool = False


class Memoria:
    def __init__(self, ruta: Path | None = None) -> None:
        self._ruta = ruta or paths.memoria_db()
        self._candado = threading.Lock()
        self._conexion: sqlite3.Connection | None = None
        self.error = ""
        try:
            self._ruta.parent.mkdir(parents=True, exist_ok=True)
            self._conexion = sqlite3.connect(self._ruta, check_same_thread=False)
            self._conexion.executescript(_ESQUEMA)
        except (OSError, sqlite3.Error) as error:
            log.warning("No se pudo abrir la memoria %s: %s", self._ruta, error)
            self.error = f"Cece no puede recordar nada entre charlas ({error})."
            self._conexion = None

    @property
    def disponible(self) -> bool:
        return self._conexion is not None

    def cerrar(self) -> None:
        with self._candado:
            if self._conexion is not None:
                self._conexion.close()
                self._conexion = None

    # --- Recuerdos --------------------------------------------------------------

    def recuerdos(self) -> list[Recuerdo]:
        filas = self._leer("SELECT id, texto, creado FROM recuerdos ORDER BY id")
        return [Recuerdo(f[0], f[1], datetime.fromisoformat(f[2])) for f in filas]

    def recuerdo(self, numero: int) -> Recuerdo | None:
        return next((r for r in self.recuerdos() if r.numero == numero), None)

    def recordar(self, texto: str) -> Recuerdo:
        """Guarda un dato. Si ya estaba escrito igual, devuelve el que había."""
        texto = " ".join(texto.split())[:LARGO_MAXIMO]
        if not texto:
            raise ValueError("No hay nada que recordar.")
        conexion = self._exigir()
        with self._candado, conexion:
            for numero, existente in conexion.execute("SELECT id, texto FROM recuerdos"):
                if existente.casefold() == texto.casefold():
                    return Recuerdo(numero, existente, datetime.now())
            (cuantos,) = conexion.execute("SELECT COUNT(*) FROM recuerdos").fetchone()
            if cuantos >= MAXIMO_DE_RECUERDOS:
                raise MemoriaLlena(
                    f"Ya recuerdo {MAXIMO_DE_RECUERDOS} cosas, que es el máximo. "
                    "Hay que olvidar alguna antes."
                )
            ahora = datetime.now()
            cursor = conexion.execute(
                "INSERT INTO recuerdos (texto, creado) VALUES (?, ?)", (texto, ahora.isoformat())
            )
        return Recuerdo(int(cursor.lastrowid or 0), texto, ahora)

    def olvidar(self, numero: int) -> bool:
        return self._borrar("recuerdos", numero)

    # --- Recordatorios ----------------------------------------------------------

    def agendar(self, texto: str, cuando: datetime) -> Recordatorio:
        texto = " ".join(texto.split())[:LARGO_MAXIMO]
        if not texto:
            raise ValueError("No hay nada que recordar.")
        conexion = self._exigir()
        with self._candado, conexion:
            cursor = conexion.execute(
                "INSERT INTO recordatorios (texto, cuando, creado) VALUES (?, ?, ?)",
                (texto, cuando.isoformat(timespec="seconds"), datetime.now().isoformat()),
            )
        return Recordatorio(int(cursor.lastrowid or 0), texto, cuando.replace(microsecond=0))

    def pendientes(self) -> list[Recordatorio]:
        """Los que todavía no se avisaron, del más próximo al más lejano."""
        filas = self._leer(
            "SELECT id, texto, cuando FROM recordatorios WHERE avisado = 0 ORDER BY cuando, id"
        )
        return [Recordatorio(f[0], f[1], datetime.fromisoformat(f[2])) for f in filas]

    def recordatorio(self, numero: int) -> Recordatorio | None:
        return next((r for r in self.pendientes() if r.numero == numero), None)

    def vencidos(self, ahora: datetime | None = None) -> list[Recordatorio]:
        momento = ahora or datetime.now()
        return [r for r in self.pendientes() if r.cuando <= momento]

    def marcar_avisado(self, numero: int) -> None:
        conexion = self._conexion
        if conexion is None:
            return
        with self._candado, conexion:
            conexion.execute("UPDATE recordatorios SET avisado = 1 WHERE id = ?", (numero,))

    def cancelar(self, numero: int) -> bool:
        return self._borrar("recordatorios", numero)

    # --- Internos ---------------------------------------------------------------

    def _exigir(self) -> sqlite3.Connection:
        if self._conexion is None:
            raise SinMemoria(self.error or "La memoria no está disponible.")
        return self._conexion

    def _leer(self, consulta: str) -> list[tuple[int, str, str]]:
        conexion = self._conexion
        if conexion is None:
            return []
        with self._candado:
            return list(conexion.execute(consulta))

    def _borrar(self, tabla: str, numero: int) -> bool:
        conexion = self._conexion
        if conexion is None:
            return False
        with self._candado, conexion:
            cursor = conexion.execute(f"DELETE FROM {tabla} WHERE id = ?", (numero,))  # noqa: S608
        return cursor.rowcount > 0


def para_el_prompt(recuerdos: list[Recuerdo]) -> str:
    """Lo que se le agrega al prompt de sistema: los datos con su número."""
    if not recuerdos:
        return "Todavía no te pidió que recuerdes nada."
    lineas = "\n".join(f"{r.numero}: {r.texto}" for r in recuerdos)
    return f"Lo que tu usuario te pidió que recuerdes (número: dato):\n{lineas}"
