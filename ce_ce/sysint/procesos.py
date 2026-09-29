"""Qué está corriendo y qué se está bajando, para «avisame cuando termine» (Fase 6).

Sólo lee `/proc` y la carpeta de descargas: no toca ningún proceso ni archivo.
"""

from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

# Lo que dejan los navegadores mientras bajan un archivo: Firefox «.part»,
# Chrome y Chromium «.crdownload». Cuando termina, el archivo toma su nombre.
_EXTENSIONES_A_MEDIAS = (".part", ".crdownload")


@dataclass(frozen=True)
class Proceso:
    pid: int
    nombre: str


def _plano(texto: str) -> str:
    descompuesto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in descompuesto if not unicodedata.combining(c)).strip()


def buscar(nombre: str, proc: Path = Path("/proc")) -> list[Proceso]:
    """Los procesos cuyo nombre (o el del programa que ejecutan) contiene `nombre`.

    Se excluye este mismo proceso: si no, «avisame cuando termine ce-ce» se
    esperaría a sí mismo.
    """
    buscado = _plano(nombre)
    if not buscado:
        return []
    propio = os.getpid()
    encontrados = []
    for carpeta in proc.iterdir():
        if not carpeta.name.isdecimal() or int(carpeta.name) == propio:
            continue
        try:
            comm = (carpeta / "comm").read_text().strip()
            argv = (carpeta / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue  # terminó mientras se miraba, o es de otro usuario
        programa = Path(argv[0].decode("utf-8", "replace")).name if argv and argv[0] else ""
        if buscado in _plano(comm) or (programa and buscado in _plano(programa)):
            encontrados.append(Proceso(int(carpeta.name), programa or comm))
    return encontrados


def existe(pid: int, proc: Path = Path("/proc")) -> bool:
    return (proc / str(pid)).is_dir()


def carpeta_de_descargas() -> Path:
    """La de `xdg-user-dirs` («Descargas» en castellano), o la de siempre."""
    return _carpeta_xdg("DOWNLOAD", ("Descargas", "Downloads"))


def carpeta_de_documentos() -> Path:
    return _carpeta_xdg("DOCUMENTS", ("Documentos", "Documents"))


def _carpeta_xdg(clave: str, nombres: tuple[str, ...]) -> Path:
    archivo = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "user-dirs.dirs"
    try:
        texto = archivo.read_text(encoding="utf-8")
    except OSError:
        texto = ""
    encontrada = re.search(rf'^XDG_{clave}_DIR="(.+)"', texto, re.MULTILINE)
    if encontrada:
        return Path(encontrada[1].replace("$HOME", str(Path.home())))
    for nombre in nombres:
        if (Path.home() / nombre).is_dir():
            return Path.home() / nombre
    return Path.home() / nombres[0]


def descargas_a_medias(carpeta: Path | None = None) -> list[str]:
    """Los archivos que un navegador todavía está bajando, sin la extensión temporal."""
    try:
        return sorted(
            p.name.removesuffix(p.suffix)
            for p in (carpeta or carpeta_de_descargas()).iterdir()
            if p.suffix in _EXTENSIONES_A_MEDIAS
        )
    except OSError:
        return []
