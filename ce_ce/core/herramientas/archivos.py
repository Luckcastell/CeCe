"""Más herramientas de archivos: buscar, abrir, copiar, mover, carpetas y papelera.

Mismos límites que crear y leer (`sistema.py`): dentro de la carpeta personal,
nada oculto, y nunca pisar un archivo que ya existe. Con eso, copiar, crear una
carpeta o mover **un archivo** se pueden deshacer y no piden contraseña (decidido
el 23/09/2026); mover **una carpeta entera** sí la pide: se deshace, pero mover
«Documentos» por un malentendido es peligroso. Vaciar la papelera no tiene
vuelta atrás: contraseña siempre.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
import unicodedata
import urllib.parse
from collections.abc import Callable
from pathlib import Path

from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.core.herramientas.sistema import _dentro_de_casa, _FueraDeLugar, _resolver

Abrir = Callable[[str], None]

MAXIMO_DE_RESULTADOS = 30
SEGUNDOS_BUSCANDO = 6.0
# Carpetas que no vale la pena recorrer: dependencias y cachés, enormes.
_SALTEAR = {"node_modules", "__pycache__", "venv", "site-packages", "snap"}
# Lo que abrir no abre: ejecutaría algo en vez de mostrarlo.
_EJECUTABLES = {".desktop", ".appimage", ".run", ".sh", ".bin", ".exe"}
_TEXTO = {".txt", ".md", ".csv", ".json", ".py", ".html", ".xml", ".log", ".ini", ".toml",
          ".yaml", ".yml", ".tex", ".js", ".css", ".c", ".h", ".sh", ".conf"}  # fmt: skip


def _plano(texto: str) -> str:
    descompuesto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in descompuesto if not unicodedata.combining(c))


def _recorrer(carpeta: Path) -> list[Path]:
    """Los archivos visibles de una carpeta, hasta que se acabe el tiempo."""
    limite = time.monotonic() + SEGUNDOS_BUSCANDO
    archivos: list[Path] = []
    for raiz, carpetas, nombres in os.walk(carpeta):
        carpetas[:] = [c for c in carpetas if not c.startswith(".") and c not in _SALTEAR]
        archivos.extend(Path(raiz) / n for n in nombres if not n.startswith("."))
        archivos.extend(Path(raiz) / c for c in carpetas)
        if time.monotonic() > limite:
            break
    return archivos


def _en_casa(ruta: str) -> Path:
    camino = _resolver(ruta)
    _dentro_de_casa(camino)
    return camino


def _destino_libre(origen: Path, destino: str) -> Path:
    """El destino final: dentro de la carpeta si es una; nunca uno que exista."""
    final = _en_casa(destino)
    if final.is_dir():
        final = final / origen.name
    if final.exists():
        raise _FueraDeLugar(f"Ya existe {final}; no lo piso. Elegí otro nombre.")
    if not final.parent.is_dir():
        raise _FueraDeLugar(f"No existe la carpeta {final.parent}.")
    if final == origen or origen in final.parents:
        raise _FueraDeLugar("No se puede poner una carpeta dentro de sí misma.")
    return final


def _papelera() -> list[tuple[str, str]]:
    """(uri en la papelera, ruta original) de cada cosa en la papelera."""
    resultado = subprocess.run(
        ["gio", "trash", "--list"], capture_output=True, text=True, timeout=10, check=False
    )
    entradas = []
    for linea in resultado.stdout.splitlines():
        uri, _, original = linea.partition("\t")
        if uri:
            entradas.append((uri, original or urllib.parse.unquote(uri.rsplit("/", 1)[-1])))
    return entradas


def herramientas_de_archivos(abrir: Abrir) -> list[Herramienta]:
    def buscar_archivos(nombre: str, carpeta: str = "~") -> str:
        try:
            base = _en_casa(carpeta)
        except _FueraDeLugar as motivo:
            return str(motivo)
        buscado = _plano(nombre)
        encontrados = [p for p in _recorrer(base) if buscado in _plano(p.name)]
        if not encontrados:
            return f"No encontré nada que se llame «{nombre}» en {base}."
        lineas = [f"{p}{'/' if p.is_dir() else ''}" for p in encontrados[:MAXIMO_DE_RESULTADOS]]
        sobran = len(encontrados) - MAXIMO_DE_RESULTADOS
        return "Encontré:\n" + "\n".join(lineas) + (f"\n… y {sobran} más." if sobran > 0 else "")

    def buscar_texto_en_archivos(texto: str, carpeta: str = "~") -> str:
        try:
            base = _en_casa(carpeta)
        except _FueraDeLugar as motivo:
            return str(motivo)
        buscado = _plano(texto)
        encontrados = []
        for archivo in _recorrer(base):
            if archivo.suffix.lower() not in _TEXTO or not archivo.is_file():
                continue
            try:
                if archivo.stat().st_size > 2_000_000:
                    continue
                for numero, linea in enumerate(archivo.read_text(errors="ignore").splitlines(), 1):
                    if buscado in _plano(linea):
                        encontrados.append(f"{archivo}, línea {numero}: {linea.strip()[:120]}")
                        break
            except OSError:
                continue
            if len(encontrados) >= MAXIMO_DE_RESULTADOS:
                break
        if not encontrados:
            return f"Ningún archivo de texto de {base} dice «{texto}»."
        return "Lo dicen:\n" + "\n".join(encontrados)

    def comprobar_apertura(ruta: str) -> str | None:
        camino = _resolver(ruta)
        if not camino.exists():
            return f"No existe {camino}."
        if camino.suffix.lower() in _EJECUTABLES or (
            camino.is_file() and os.access(camino, os.X_OK) and camino.suffix.lower() not in _TEXTO
        ):
            return f"{camino.name} es un programa: abrirlo lo ejecutaría, y eso no lo hago."
        return None

    def abrir_archivo(ruta: str) -> str:
        problema = comprobar_apertura(ruta)
        if problema:
            return problema
        camino = _resolver(ruta)
        abrir(str(camino))
        return f"Abrí {camino} con su programa."

    def copiar(origen: str, destino: str) -> str:
        try:
            desde = _en_casa(origen)
            if not desde.exists():
                return f"No existe {desde}."
            hacia = _destino_libre(desde, destino)
        except _FueraDeLugar as motivo:
            return f"No lo copié. {motivo}"
        if desde.is_dir():
            shutil.copytree(desde, hacia)
        else:
            shutil.copy2(desde, hacia)
        return f"Copié {desde} a {hacia}."

    def comprobar_movida(origen: str, destino: str) -> str | None:
        try:
            desde = _en_casa(origen)
            if not desde.exists():
                return f"No existe {desde}; no se movió nada."
            if desde == Path.home().resolve():
                return "No muevo la carpeta personal."
            _destino_libre(desde, destino)
        except _FueraDeLugar as motivo:
            return f"No lo moví. {motivo}"
        return None

    def mover(origen: str, destino: str) -> str:
        problema = comprobar_movida(origen, destino)
        if problema:
            return problema
        desde = _en_casa(origen)
        hacia = _destino_libre(desde, destino)
        shutil.move(desde, hacia)
        return f"Moví {desde} a {hacia}."

    def describir_movida(origen: str, destino: str) -> str:
        desde = _resolver(origen)
        try:
            hacia: Path | str = _destino_libre(desde, destino)
        except _FueraDeLugar:
            hacia = destino
        tipo = "la carpeta entera" if desde.is_dir() else "el archivo"
        return f"Mover {tipo} {desde} a {hacia}"

    def crear_carpeta(ruta: str) -> str:
        try:
            camino = _en_casa(ruta)
        except _FueraDeLugar as motivo:
            return f"No la creé. {motivo}"
        if camino.exists():
            return f"Ya existe {camino}."
        camino.mkdir(parents=True)
        return f"Creé la carpeta {camino}."

    def ver_papelera() -> str:
        entradas = _papelera()
        if not entradas:
            return "La papelera está vacía."
        lineas = [original for _uri, original in entradas[:MAXIMO_DE_RESULTADOS]]
        return f"En la papelera hay {len(entradas)} cosas:\n" + "\n".join(lineas)

    def restaurar(nombre: str) -> str:
        buscado = _plano(nombre)
        coincidencias = [
            (uri, original)
            for uri, original in _papelera()
            if buscado in _plano(Path(original).name)
        ]
        if not coincidencias:
            return f"No hay nada que se llame «{nombre}» en la papelera."
        if len(coincidencias) > 1:
            nombres = ", ".join(o for _u, o in coincidencias[:10])
            return f"Hay varias que coinciden: {nombres}. ¿Cuál?"
        uri, original = coincidencias[0]
        if Path(original).exists():
            return f"Ya hay algo en {original}; no lo piso."
        resultado = subprocess.run(
            ["gio", "trash", "--restore", uri], capture_output=True, text=True, timeout=30,
            check=False,
        )  # fmt: skip
        if resultado.returncode != 0:
            return f"No pude restaurarlo: {resultado.stderr.strip()}"
        return f"Restauré {original}."

    def comprobar_vaciado() -> str | None:
        return None if _papelera() else "La papelera ya está vacía."

    def vaciar_papelera() -> str:
        cuantas = len(_papelera())
        subprocess.run(["gio", "trash", "--empty"], capture_output=True, timeout=120, check=False)
        return f"Vacié la papelera ({cuantas} cosas)."

    return [
        Herramienta(
            nombre="buscar_archivos",
            descripcion=(
                "Busca archivos y carpetas por su nombre (o parte), dentro de la carpeta "
                "personal o de la que se indique. Sirve cuando no se sabe dónde está algo."
            ),
            parametros=(
                Parametro("nombre", "string", "El nombre o parte del nombre."),
                Parametro(
                    "carpeta", "string", "Dónde buscar (por defecto, toda la personal).", False
                ),
            ),
            ejecutar=buscar_archivos,
            destructiva=False,
            disparadores=(
                r"\b(busca|encontra|donde (esta|quedo|guarde))(me)?\b.*"
                r"\b(archivo|carpeta|foto|documento)\b",
            ),
            describir=lambda nombre, carpeta="~": f"Buscar archivos «{nombre}» en {carpeta}",
        ),
        Herramienta(
            nombre="buscar_texto_en_archivos",
            descripcion="Busca qué archivos de texto dicen algo (dentro de su contenido).",
            parametros=(
                Parametro("texto", "string", "Lo que tienen que decir."),
                Parametro(
                    "carpeta", "string", "Dónde buscar (por defecto, toda la personal).", False
                ),
            ),
            ejecutar=buscar_texto_en_archivos,
            destructiva=False,
            describir=lambda texto, carpeta="~": f"Buscar «{texto}» dentro de archivos",
        ),
        Herramienta(
            nombre="abrir_archivo",
            descripcion="Abre un archivo o una carpeta con su programa (un PDF, una foto…).",
            parametros=(Parametro("ruta", "string", "El archivo o carpeta a abrir."),),
            ejecutar=abrir_archivo,
            destructiva=False,
            describir=lambda ruta: f"Abrir {_resolver(ruta)}",
        ),
        Herramienta(
            nombre="copiar",
            descripcion=(
                "Copia un archivo o una carpeta a otro lugar o con otro nombre. Nunca pisa "
                "algo que ya existe."
            ),
            parametros=(
                Parametro("origen", "string", "Lo que hay que copiar."),
                Parametro("destino", "string", "La carpeta de destino, o el nombre nuevo."),
            ),
            ejecutar=copiar,
            destructiva=False,
            disparadores=(
                r"\bcopia(me|lo|la)?\b.*\b(archivo|carpeta|a (la carpeta|descargas|documentos))\b",
            ),
            describir=lambda origen, destino: f"Copiar {_resolver(origen)} a {destino}",
        ),
        Herramienta(
            nombre="mover",
            descripcion=(
                "Mueve o renombra un archivo o una carpeta. Nunca pisa algo que ya existe. "
                "Mover una carpeta entera requiere que el usuario lo confirme."
            ),
            parametros=(
                Parametro("origen", "string", "Lo que hay que mover o renombrar."),
                Parametro("destino", "string", "La carpeta de destino, o el nombre nuevo."),
            ),
            ejecutar=mover,
            destructiva=True,
            inofensiva_si=lambda origen, destino: _resolver(origen).is_file(),
            disparadores=(r"\b(move|mueve|renombra|cambiale el nombre)(me|lo|la)?\b",),
            describir=describir_movida,
            comprobar=comprobar_movida,
        ),
        Herramienta(
            nombre="crear_carpeta",
            descripcion="Crea una carpeta nueva.",
            parametros=(Parametro("ruta", "string", "La carpeta a crear."),),
            ejecutar=crear_carpeta,
            destructiva=False,
            disparadores=(r"\bcrea(me)? (una )?carpeta\b",),
            describir=lambda ruta: f"Crear la carpeta {_resolver(ruta)}",
        ),
        Herramienta(
            nombre="ver_papelera",
            descripcion="Qué hay en la papelera.",
            ejecutar=ver_papelera,
            destructiva=False,
            describir=lambda: "Mirar la papelera",
        ),
        Herramienta(
            nombre="restaurar_de_papelera",
            descripcion="Saca algo de la papelera y lo devuelve a donde estaba, por su nombre.",
            parametros=(Parametro("nombre", "string", "El nombre del archivo o carpeta."),),
            ejecutar=restaurar,
            destructiva=False,
            disparadores=(r"\b(restaura|recupera|saca de la papelera)(me|lo|la)?\b",),
            describir=lambda nombre: f"Restaurar «{nombre}» de la papelera",
        ),
        Herramienta(
            nombre="vaciar_papelera",
            descripcion=(
                "Vacía la papelera: lo que haya se borra para siempre. Requiere confirmación."
            ),
            ejecutar=vaciar_papelera,
            destructiva=True,
            disparadores=(r"\bvacia(me)? la papelera\b",),
            describir=lambda: (
                f"Vaciar la papelera: {len(_papelera())} cosas se borran para siempre"
            ),
            comprobar=comprobar_vaciado,
        ),
    ]
