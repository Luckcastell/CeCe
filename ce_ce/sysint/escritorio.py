"""Lanzar aplicaciones y mandar cosas a la papelera, como lo haría GNOME.

Se pasa siempre por las herramientas del escritorio (`gtk-launch`, `gio trash`)
en vez de reimplementarlas: así se respetan las entradas `.desktop`, la papelera
de cada disco y lo que Flatpak deje ver desde adentro del sandbox.
"""

from __future__ import annotations

import configparser
import gettext
import logging
import os
import shutil
import subprocess
import unicodedata
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)


class ErrorDeEscritorio(Exception):
    """Algo del sistema no respondió. El mensaje se le pasa tal cual al modelo."""


@dataclass(frozen=True)
class Aplicacion:
    id: str
    nombre: str
    # Todos los nombres por los que se la puede pedir: el traducido, el original
    # en inglés y el identificador. «Configuración» y «Settings» son la misma.
    alias: tuple[str, ...] = ()


def _normalizar(texto: str) -> str:
    """Sin tildes ni mayúsculas: «Cálculo» y «calculo» tienen que encontrarse."""
    descompuesto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in descompuesto if not unicodedata.combining(c)).strip()


# Ubuntu no traduce los `.desktop` con `Name[es]`: los deja en inglés y los
# traduce por gettext con el dominio de `X-Ubuntu-Gettext-Domain`.
_TRADUCCIONES_UBUNTU = "/usr/share/locale-langpack"


def _traducir(texto: str, dominio: str) -> str:
    if not dominio:
        return texto
    return gettext.translation(dominio, _TRADUCCIONES_UBUNTU, fallback=True).gettext(texto)


def _carpetas_de_aplicaciones() -> list[Path]:
    datos_usuario = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")
    datos_sistema = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    bases = [datos_usuario, *datos_sistema.split(":")]
    return [Path(base) / "applications" for base in bases if base]


def listar_aplicaciones() -> list[Aplicacion]:
    """Las aplicaciones visibles en el menú, sin repetir (la del usuario gana)."""
    vistas: dict[str, Aplicacion] = {}
    for carpeta in _carpetas_de_aplicaciones():
        if not carpeta.is_dir():
            continue
        for archivo in sorted(carpeta.glob("*.desktop")):
            if archivo.name in vistas:
                continue
            lector = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                lector.read(archivo, encoding="utf-8")
                entrada = lector["Desktop Entry"]
            except (configparser.Error, KeyError, UnicodeDecodeError, OSError):
                continue
            if entrada.get("NoDisplay", "false") == "true" or entrada.get("Type") != "Application":
                continue
            original = entrada.get("Name") or archivo.stem
            nombre = entrada.get("Name[es]") or _traducir(
                original, entrada.get("X-Ubuntu-Gettext-Domain", "")
            )
            vistas[archivo.name] = Aplicacion(
                id=archivo.stem,
                nombre=nombre,
                alias=tuple(_normalizar(n) for n in {nombre, original, archivo.stem}),
            )
    return list(vistas.values())


def buscar_aplicacion(pedido: str) -> Aplicacion | None:
    """Coincidencia exacta primero; si no, la de nombre más corto que lo contenga."""
    buscado = _normalizar(pedido)
    if not buscado:
        return None
    aplicaciones = listar_aplicaciones()
    for aplicacion in aplicaciones:
        if buscado in aplicacion.alias:
            return aplicacion
    parecidas = [a for a in aplicaciones if any(buscado in alias for alias in a.alias)]
    return min(parecidas, key=lambda a: len(a.nombre), default=None)


def abrir_aplicacion(aplicacion: Aplicacion) -> None:
    if shutil.which("gtk-launch") is None:
        raise ErrorDeEscritorio("no está instalado gtk-launch")
    # Desacoplado: la aplicación abierta no tiene que morir si Cece se cierra.
    subprocess.Popen(
        ["gtk-launch", aplicacion.id],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def mover_a_papelera(ruta: Path) -> None:
    if shutil.which("gio") is None:
        raise ErrorDeEscritorio("no está instalado gio")
    resultado = subprocess.run(
        ["gio", "trash", "--", str(ruta)], capture_output=True, text=True, timeout=30
    )
    if resultado.returncode != 0:
        raise ErrorDeEscritorio(resultado.stderr.strip() or "gio trash falló")
