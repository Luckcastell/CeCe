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
CREATE TABLE IF NOT EXISTS listas (
    id INTEGER PRIMARY KEY,
    lista TEXT NOT NULL,
    elemento TEXT NOT NULL,
    creado TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS listas_por_nombre ON listas(lista, id);
CREATE TABLE IF NOT EXISTS contactos (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    telefono TEXT NOT NULL DEFAULT '',
    mail TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS uso_de_mapas (
    id INTEGER PRIMARY KEY,
    cuando TEXT NOT NULL,
    que TEXT NOT NULL,
    tipo TEXT NOT NULL DEFAULT '',
    falto TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS lugares (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    direccion TEXT NOT NULL,
    latitud REAL NOT NULL,
    longitud REAL NOT NULL,
    predeterminado INTEGER NOT NULL DEFAULT 0
);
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
class Contacto:
    numero: int
    nombre: str
    telefono: str = ""
    mail: str = ""


@dataclass(frozen=True)
class Lugar:
    """Un lugar guardado («casa», «trabajo»), con las coordenadas ya buscadas:
    no hace falta volver a buscar la dirección cada vez."""

    numero: int
    nombre: str
    direccion: str
    latitud: float
    longitud: float
    predeterminado: bool = False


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

    # --- Listas (la de compras, la de pendientes…) --------------------------------

    def agregar_a_lista(self, lista: str, elementos: list[str]) -> list[str]:
        """Agrega lo que no estaba; devuelve lo agregado."""
        nombre = _nombre_de_lista(lista)
        existentes = {e.casefold() for e in self.lista(nombre)}
        nuevos = []
        for elemento in elementos:
            limpio = " ".join(elemento.split())[:LARGO_MAXIMO]
            if limpio and limpio.casefold() not in existentes:
                existentes.add(limpio.casefold())
                nuevos.append(limpio)
        conexion = self._exigir()
        with self._candado, conexion:
            conexion.executemany(
                "INSERT INTO listas (lista, elemento, creado) VALUES (?, ?, ?)",
                [(nombre, e, datetime.now().isoformat()) for e in nuevos],
            )
        return nuevos

    def lista(self, lista: str) -> list[str]:
        conexion = self._conexion
        if conexion is None:
            return []
        with self._candado:
            return [
                fila[0]
                for fila in conexion.execute(
                    "SELECT elemento FROM listas WHERE lista = ? ORDER BY id",
                    (_nombre_de_lista(lista),),
                )
            ]

    def listas(self) -> dict[str, int]:
        """Cada lista con cuántas cosas tiene."""
        conexion = self._conexion
        if conexion is None:
            return {}
        with self._candado:
            return dict(
                conexion.execute(
                    "SELECT lista, COUNT(*) FROM listas GROUP BY lista ORDER BY MIN(id)"
                ).fetchall()
            )

    def quitar_de_lista(self, lista: str, elemento: str) -> str | None:
        """Quita el elemento (sin distinguir mayúsculas); devuelve cuál, o None."""
        nombre = _nombre_de_lista(lista)
        buscado = " ".join(elemento.split()).casefold()
        conexion = self._conexion
        if conexion is None:
            return None
        with self._candado, conexion:
            for numero, texto in conexion.execute(
                "SELECT id, elemento FROM listas WHERE lista = ? ORDER BY id", (nombre,)
            ).fetchall():
                if texto.casefold() == buscado:
                    conexion.execute("DELETE FROM listas WHERE id = ?", (numero,))
                    return str(texto)
        return None

    def borrar_lista(self, lista: str) -> int:
        conexion = self._conexion
        if conexion is None:
            return 0
        with self._candado, conexion:
            cursor = conexion.execute(
                "DELETE FROM listas WHERE lista = ?", (_nombre_de_lista(lista),)
            )
        return cursor.rowcount

    # --- La agenda (24/09/2026) ----------------------------------------------------
    # El número de un WhatsApp sale de acá, buscado por el código, y no del
    # modelo: una vez inventó uno.

    def contactos(self) -> list[Contacto]:
        conexion = self._conexion
        if conexion is None:
            return []
        with self._candado:
            filas = conexion.execute(
                "SELECT id, nombre, telefono, mail FROM contactos ORDER BY nombre"
            ).fetchall()
        return [Contacto(*fila) for fila in filas]

    def guardar_contacto(self, nombre: str, telefono: str = "", mail: str = "") -> Contacto:
        """Agrega o completa un contacto (lo que no se pasa, se conserva)."""
        nombre = " ".join(nombre.split())[:LARGO_MAXIMO]
        if not nombre:
            raise ValueError("Falta el nombre del contacto.")
        existente = self.contacto(nombre, exacto=True)
        conexion = self._exigir()
        with self._candado, conexion:
            if existente is None:
                cursor = conexion.execute(
                    "INSERT INTO contactos (nombre, telefono, mail) VALUES (?, ?, ?)",
                    (nombre, telefono, mail),
                )
                return Contacto(int(cursor.lastrowid or 0), nombre, telefono, mail)
            telefono, mail = telefono or existente.telefono, mail or existente.mail
            conexion.execute(
                "UPDATE contactos SET telefono = ?, mail = ? WHERE id = ?",
                (telefono, mail, existente.numero),
            )
        return Contacto(existente.numero, existente.nombre, telefono, mail)

    def contacto(self, nombre: str, exacto: bool = False) -> Contacto | None:
        """Por nombre completo, o por el de pila si es uno solo el que coincide."""
        buscado = _plano_de(nombre)
        if not buscado:
            return None
        todos = self.contactos()
        iguales = [c for c in todos if _plano_de(c.nombre) == buscado]
        if iguales or exacto:
            return iguales[0] if iguales else None
        palabras = set(buscado.split())
        parecidos = [c for c in todos if palabras & set(_plano_de(c.nombre).split())]
        return parecidos[0] if len(parecidos) == 1 else None

    def borrar_contacto(self, numero: int) -> bool:
        return self._borrar("contactos", numero)

    # --- Los lugares (mapas, 29/09/2026) --------------------------------------------
    # El predeterminado es el origen cuando el pedido no dice desde dónde.

    def lugares(self) -> list[Lugar]:
        conexion = self._conexion
        if conexion is None:
            return []
        with self._candado:
            filas = conexion.execute(
                "SELECT id, nombre, direccion, latitud, longitud, predeterminado FROM lugares "
                "ORDER BY predeterminado DESC, nombre"
            ).fetchall()
        return [Lugar(n, nombre, d, la, lo, bool(p)) for n, nombre, d, la, lo, p in filas]

    def lugar(self, nombre: str) -> Lugar | None:
        """Por el nombre, sin tildes ni artículos: «mi casa», «la casa» y «Casa»
        son el mismo."""
        buscado = _sin_articulos(nombre)
        if not buscado:
            return None
        return next((g for g in self.lugares() if _sin_articulos(g.nombre) == buscado), None)

    def lugar_predeterminado(self) -> Lugar | None:
        return next((g for g in self.lugares() if g.predeterminado), None)

    def guardar_lugar(self, nombre: str, direccion: str, latitud: float, longitud: float) -> Lugar:
        """Uno nuevo. Nunca pisa uno con el mismo nombre (ValueError). El
        primero que se guarda queda como predeterminado."""
        nombre = " ".join(nombre.split())[:LARGO_MAXIMO]
        if not nombre:
            raise ValueError("Falta el nombre del lugar.")
        if self.lugar(nombre) is not None:
            raise ValueError(f"Ya hay un lugar que se llama «{nombre}».")
        primero = not self.lugares()
        conexion = self._exigir()
        with self._candado, conexion:
            cursor = conexion.execute(
                "INSERT INTO lugares (nombre, direccion, latitud, longitud, predeterminado) "
                "VALUES (?, ?, ?, ?, ?)",
                (nombre, direccion[:LARGO_MAXIMO], latitud, longitud, int(primero)),
            )
        return Lugar(int(cursor.lastrowid or 0), nombre, direccion, latitud, longitud, primero)

    def predeterminar_lugar(self, numero: int) -> bool:
        conexion = self._conexion
        if conexion is None:
            return False
        with self._candado, conexion:
            if conexion.execute("SELECT 1 FROM lugares WHERE id = ?", (numero,)).fetchone() is None:
                return False
            conexion.execute("UPDATE lugares SET predeterminado = (id = ?)", (numero,))
        return True

    def borrar_lugar(self, numero: int) -> bool:
        """Si era el predeterminado, pasa a serlo el que quede primero."""
        borrado = self._borrar("lugares", numero)
        restantes = self.lugares()
        if borrado and restantes and not any(g.predeterminado for g in restantes):
            self.predeterminar_lugar(restantes[0].numero)
        return borrado

    # --- Lo que les faltó a los mapas (fase 2, 30/09/2026) ------------------------
    # Para decidir si vale la pena Google Maps: sólo qué se pidió y qué faltó,
    # nunca el nombre ni la dirección. No sale de la máquina.

    def anotar_uso_de_mapas(self, que: str, tipo: str = "", falto: str = "") -> None:
        conexion = self._conexion
        if conexion is None:
            return
        with self._candado, conexion:
            conexion.execute(
                "INSERT INTO uso_de_mapas (cuando, que, tipo, falto) VALUES (?, ?, ?, ?)",
                (datetime.now().isoformat(timespec="seconds"), que, tipo, falto),
            )

    def uso_de_mapas(self, desde: datetime) -> list[tuple[str, str, str]]:
        """(qué, tipo, qué faltó) de cada pedido desde esa fecha."""
        conexion = self._conexion
        if conexion is None:
            return []
        with self._candado:
            return list(conexion.execute(
                "SELECT que, tipo, falto FROM uso_de_mapas WHERE cuando >= ? ORDER BY id",
                (desde.isoformat(timespec="seconds"),),
            ))  # fmt: skip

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


def _plano_de(texto: str) -> str:
    import unicodedata

    descompuesto = unicodedata.normalize("NFKD", texto.casefold())
    sin_tildes = "".join(c for c in descompuesto if not unicodedata.combining(c))
    return " ".join(sin_tildes.split())


def _nombre_de_lista(lista: str) -> str:
    """«la lista de compras», «Compras» y «compras» son la misma lista."""
    plano = " ".join(lista.casefold().split())
    for prefijo in ("la lista de ", "lista de ", "la lista ", "lista "):
        plano = plano.removeprefix(prefijo)
    return plano or "general"


def para_el_prompt(recuerdos: list[Recuerdo]) -> str:
    """Lo que se le agrega al prompt de sistema: los datos con su número."""
    if not recuerdos:
        return "Todavía no te pidió que recuerdes nada."
    lineas = "\n".join(f"{r.numero}: {r.texto}" for r in recuerdos)
    return f"Lo que tu usuario te pidió que recuerdes (número: dato):\n{lineas}"


_ARTICULOS = {"el", "la", "los", "las", "mi", "mis", "de", "del", "al", "a"}


def _sin_articulos(texto: str) -> str:
    """«Mi casa» → «casa»; «el trabajo» → «trabajo». Sin puntuación."""
    import re

    palabras = re.findall(r"\w+", _plano_de(texto))
    return " ".join(p for p in palabras if p not in _ARTICULOS) or " ".join(palabras)
