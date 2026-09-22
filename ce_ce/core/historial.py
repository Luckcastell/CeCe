"""Las charlas guardadas, en SQLite.

Una charla se escribe acá sólo cuando se guarda (a mano o con el autoguardado):
lo que no se guardó vive en memoria y se pierde al cerrar, que es lo que se
pidió. La idea no es acumular charlas sino tener pocas, una por trabajo, para
retomarlas con su contexto. Por eso junto con la transcripción se guarda la
**memoria del modelo**: al abrir una charla, Cece sigue sabiendo de qué se
hablaba.

La contraseña nunca llega acá: las acciones se guardan con su descripción y
cómo terminó el pedido, y la memoria del modelo no la contiene nunca.

Un archivo que no se puede abrir no impide usar Cece: se sigue sin guardar y
se avisa una vez.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ce_ce.core import paths
from ce_ce.core.cerebro.mensajes import Mensaje, a_dict, de_dict
from ce_ce.core.conversacion import Entrada, Origen, Quien

log = logging.getLogger(__name__)

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS charlas (
    id INTEGER PRIMARY KEY,
    inicio TEXT NOT NULL,
    nombre TEXT NOT NULL DEFAULT '',
    actualizada TEXT NOT NULL DEFAULT '',
    memoria TEXT NOT NULL DEFAULT '[]',
    guardada INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS entradas (
    id INTEGER PRIMARY KEY,
    charla INTEGER NOT NULL REFERENCES charlas(id),
    quien TEXT NOT NULL,
    origen TEXT NOT NULL,
    texto TEXT NOT NULL,
    momento TEXT NOT NULL,
    autorizacion TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS entradas_por_charla ON entradas(charla, id);
"""

# Columnas que se sumaron después de la primera versión, con su definición.
_COLUMNAS_NUEVAS = {
    "entradas": {"error": "TEXT NOT NULL DEFAULT ''"},
    "charlas": {
        "nombre": "TEXT NOT NULL DEFAULT ''",
        "actualizada": "TEXT NOT NULL DEFAULT ''",
        "memoria": "TEXT NOT NULL DEFAULT '[]'",
        # Las de la primera versión se guardaban solas, sin que nadie lo pidiera:
        # al migrar quedan como no guardadas, y se borran.
        "guardada": "INTEGER NOT NULL DEFAULT 0",
    },
}


@dataclass(frozen=True)
class CharlaGuardada:
    id: int
    nombre: str
    creada: datetime
    actualizada: datetime


@dataclass(frozen=True)
class CharlaAbierta:
    charla: CharlaGuardada
    entradas: list[Entrada]
    memoria: list[Mensaje]


class Historial:
    def __init__(self, ruta: Path | None = None) -> None:
        self._ruta = ruta or paths.historial_db()
        self._conexion: sqlite3.Connection | None = None
        self.error = ""
        try:
            self._ruta.parent.mkdir(parents=True, exist_ok=True)
            # Se escribe desde el hilo de la charla y se lee desde la interfaz;
            # nunca a la vez, porque la charla las ordena.
            self._conexion = sqlite3.connect(self._ruta, check_same_thread=False)
            self._conexion.executescript(_ESQUEMA)
            self._migrar()
        except (OSError, sqlite3.Error) as error:
            log.warning("No se pudo abrir el historial %s: %s", self._ruta, error)
            self.error = f"No se pueden guardar las charlas ({error})."
            self._conexion = None

    def _migrar(self) -> None:
        assert self._conexion is not None
        with self._conexion:
            for tabla, columnas in _COLUMNAS_NUEVAS.items():
                existentes = {
                    fila[1] for fila in self._conexion.execute(f"PRAGMA table_info({tabla})")
                }
                for columna, definicion in columnas.items():
                    if columna not in existentes:
                        self._conexion.execute(
                            f"ALTER TABLE {tabla} ADD COLUMN {columna} {definicion}"
                        )
            self._conexion.execute(
                "DELETE FROM entradas WHERE charla IN (SELECT id FROM charlas WHERE guardada = 0)"
            )
            self._conexion.execute("DELETE FROM charlas WHERE guardada = 0")

    @property
    def disponible(self) -> bool:
        return self._conexion is not None

    def listar(self) -> list[CharlaGuardada]:
        """Las guardadas, de la más reciente a la más vieja."""
        if self._conexion is None:
            return []
        try:
            filas = self._conexion.execute(
                "SELECT id, nombre, inicio, actualizada FROM charlas"
                " WHERE guardada = 1 ORDER BY actualizada DESC, id DESC"
            ).fetchall()
        except sqlite3.Error as error:
            log.warning("No se pudo leer el historial: %s", error)
            return []
        return [_charla(*fila) for fila in filas]

    def guardar(
        self,
        charla_id: int | None,
        nombre: str,
        entradas: Sequence[Entrada],
        memoria: Sequence[Mensaje],
    ) -> int | None:
        """Escribe la charla entera. Devuelve su id, o None si no se pudo.

        Se reescribe completa en cada guardado: son charlas cortas, y así lo
        guardado es siempre exactamente lo que se ve.
        """
        if self._conexion is None:
            return None
        ahora = datetime.now().isoformat()
        memoria_json = json.dumps([a_dict(m) for m in memoria], ensure_ascii=False)
        try:
            with self._conexion:
                if charla_id is None or not self._existe(charla_id):
                    inicio = entradas[0].momento.isoformat() if entradas else ahora
                    cursor = self._conexion.execute(
                        "INSERT INTO charlas (inicio, nombre, actualizada, memoria, guardada)"
                        " VALUES (?, ?, ?, ?, 1)",
                        (inicio, nombre, ahora, memoria_json),
                    )
                    charla_id = cursor.lastrowid
                else:
                    self._conexion.execute(
                        "UPDATE charlas SET nombre = ?, actualizada = ?, memoria = ? WHERE id = ?",
                        (nombre, ahora, memoria_json, charla_id),
                    )
                    self._conexion.execute("DELETE FROM entradas WHERE charla = ?", (charla_id,))
                self._conexion.executemany(
                    "INSERT INTO entradas"
                    " (charla, quien, origen, texto, momento, autorizacion, error)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    [
                        (
                            charla_id,
                            e.quien.value,
                            e.origen.value,
                            e.texto,
                            e.momento.isoformat(),
                            e.autorizacion,
                            e.error,
                        )
                        for e in entradas
                    ],
                )
        except sqlite3.Error as error:
            log.warning("No se pudo guardar la charla: %s", error)
            return None
        return charla_id

    def abrir(self, charla_id: int) -> CharlaAbierta | None:
        if self._conexion is None:
            return None
        try:
            cabecera = self._conexion.execute(
                "SELECT id, nombre, inicio, actualizada, memoria FROM charlas"
                " WHERE id = ? AND guardada = 1",
                (charla_id,),
            ).fetchone()
            if cabecera is None:
                return None
            filas = self._conexion.execute(
                "SELECT quien, origen, texto, momento, autorizacion, error FROM entradas"
                " WHERE charla = ? ORDER BY id",
                (charla_id,),
            ).fetchall()
        except sqlite3.Error as error:
            log.warning("No se pudo abrir la charla %s: %s", charla_id, error)
            return None
        entradas = []
        for quien, origen, texto, momento, autorizacion, fallo in filas:
            try:
                entradas.append(
                    Entrada(
                        quien=Quien(quien),
                        texto=texto,
                        origen=Origen(origen),
                        momento=datetime.fromisoformat(momento),
                        autorizacion=autorizacion,
                        error=fallo,
                    )
                )
            except ValueError:
                continue  # una fila de una versión futura: no rompe el resto
        try:
            crudos = json.loads(cabecera[4])
        except json.JSONDecodeError:
            crudos = []
        memoria = [m for m in (de_dict(c) for c in crudos) if m is not None]
        return CharlaAbierta(_charla(*cabecera[:4]), entradas, memoria)

    def renombrar(self, charla_id: int, nombre: str) -> None:
        self._escribir("UPDATE charlas SET nombre = ? WHERE id = ?", (nombre, charla_id))

    def borrar(self, charla_id: int) -> None:
        if self._conexion is None:
            return
        try:
            with self._conexion:
                self._conexion.execute("DELETE FROM entradas WHERE charla = ?", (charla_id,))
                self._conexion.execute("DELETE FROM charlas WHERE id = ?", (charla_id,))
        except sqlite3.Error as error:
            log.warning("No se pudo borrar la charla %s: %s", charla_id, error)

    def cerrar(self) -> None:
        if self._conexion is not None:
            self._conexion.close()
            self._conexion = None

    def _existe(self, charla_id: int) -> bool:
        assert self._conexion is not None
        fila = self._conexion.execute("SELECT 1 FROM charlas WHERE id = ?", (charla_id,))
        return fila.fetchone() is not None

    def _escribir(self, sql: str, parametros: tuple[object, ...]) -> None:
        if self._conexion is None:
            return
        try:
            with self._conexion:
                self._conexion.execute(sql, parametros)
        except sqlite3.Error as error:
            log.warning("No se pudo escribir en el historial: %s", error)


def _charla(charla_id: int, nombre: str, inicio: str, actualizada: str) -> CharlaGuardada:
    creada = datetime.fromisoformat(inicio)
    return CharlaGuardada(
        id=charla_id,
        nombre=nombre or f"Charla del {creada:%d/%m %H:%M}",
        creada=creada,
        actualizada=datetime.fromisoformat(actualizada) if actualizada else creada,
    )
