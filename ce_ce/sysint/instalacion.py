"""Instalar Ce.Ce en la carpeta personal, independiente del repositorio (Fase 7).

Decidido por el usuario (23/09/2026): instalación nativa, no Flatpak. Cece
actúa sobre toda la computadora (archivos, aplicaciones, procesos, PipeWire), y
una caja de Flatpak con todos esos agujeros no protegería casi nada.

Lo instalado no depende de `~/Datos/CeCe`, como la voz (PLAN.md, Fase 3):

    ~/.local/share/ce-ce/app/
        python-3.13.14/          copia del Python de uv (relocalizable)
        versiones/<fecha>-<commit>/venv/
        actual -> versiones/…    el enlace que se cambia al actualizar
        instalado.json           qué versión, de qué commit y de qué repositorio
    ~/.local/bin/ce-ce           -> app/actual/venv/bin/ce-ce
    ~/.local/share/applications/io.github.Luckcastell.CeCe.desktop
    ~/.local/share/icons/hicolor/scalable/apps/io.github.Luckcastell.CeCe.svg

Cada versión se arma en su carpeta final y recién al terminar se cambia el
enlace `actual`: si algo falla a mitad, la instalada sigue andando. La anterior
se conserva hasta la próxima actualización, porque una Cece abierta sigue
usándola (importa módulos a medida que los necesita).

Las versiones salen de `uv.lock` (`uv export --frozen`): se instala lo mismo
que se probó.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ce_ce import APP_ID, NOMBRE_ASISTENTE, VERSION
from ce_ce.core import paths

log = logging.getLogger(__name__)

PYTHON = "3.13"
# Cuántas versiones se conservan: la actual y la anterior.
VERSIONES_A_CONSERVAR = 2

Avisar = Callable[[str], None]


class NoSePudoInstalar(Exception):
    """Lleva un mensaje accionable."""


@dataclass(frozen=True)
class Instalada:
    version: str
    commit: str
    repositorio: Path
    fecha: str
    con_cambios: bool = False


# --- Dónde va cada cosa --------------------------------------------------------------


def carpeta() -> Path:
    return paths.data_dir() / "app"


def lanzador() -> Path:
    return Path.home() / ".local" / "bin" / "ce-ce"


def _datos_del_sistema() -> Path:
    crudo = os.environ.get("XDG_DATA_HOME")
    return Path(crudo) if crudo and Path(crudo).is_absolute() else Path.home() / ".local/share"


def escritorio() -> Path:
    return _datos_del_sistema() / "applications" / f"{APP_ID}.desktop"


def icono() -> Path:
    return _datos_del_sistema() / "icons/hicolor/scalable/apps" / f"{APP_ID}.svg"


def icono_del_paquete() -> Path:
    """El ícono que viaja con el código (en el repositorio y en lo instalado)."""
    return Path(__file__).resolve().parent.parent / "datos" / f"{APP_ID}.svg"


def _marca() -> Path:
    return carpeta() / "instalado.json"


# --- Qué hay instalado --------------------------------------------------------------


def instalada() -> Instalada | None:
    try:
        datos = json.loads(_marca().read_text(encoding="utf-8"))
        return Instalada(
            version=str(datos["version"]),
            commit=str(datos["commit"]),
            repositorio=Path(datos["repositorio"]),
            fecha=str(datos["fecha"]),
            con_cambios=bool(datos.get("con_cambios", False)),
        )
    except (OSError, ValueError, KeyError):
        return None


def corriendo_la_instalada() -> bool:
    """Si este proceso es el de la copia instalada, y no el del repositorio."""
    try:
        return Path(sys.prefix).resolve().is_relative_to(carpeta().resolve())
    except OSError:
        return False


def repositorio_de_este_codigo() -> Path | None:
    """La carpeta del repositorio, si este código corre desde uno."""
    raiz = Path(__file__).resolve().parent.parent.parent
    if (raiz / "pyproject.toml").is_file() and (raiz / ".git").exists():
        return raiz
    return None


def comando_instalado() -> str | None:
    """El `ce-ce` instalado, si lo hay: el que usan Super+C y el inicio de sesión."""
    destino = lanzador()
    try:
        if destino.resolve().is_relative_to(carpeta().resolve()) and destino.exists():
            return str(destino)
    except OSError:
        pass
    return None


# --- ¿Hay una versión nueva en el repositorio? ------------------------------------------


def version_nueva() -> str | None:
    """Qué trae el repositorio que la instalada no, o None.

    Sólo mira el repositorio local con git: no sale a internet. Cuenta commits,
    no cambios sin confirmar: lo que está a medio hacer no es una versión.
    """
    datos = instalada()
    if datos is None or not (datos.repositorio / ".git").exists():
        return None
    ultimo = _git(datos.repositorio, "rev-parse", "HEAD")
    if not ultimo or ultimo == datos.commit:
        return None
    # Tiene que ser una versión posterior, no otra rama cualquiera.
    es_posterior = subprocess.run(
        ["git", "-C", str(datos.repositorio), "merge-base", "--is-ancestor", datos.commit, ultimo],
        capture_output=True,
        check=False,
    )
    if es_posterior.returncode != 0:
        return None
    cuantos = _git(datos.repositorio, "rev-list", "--count", f"{datos.commit}..{ultimo}")
    titulo = _git(datos.repositorio, "log", "-1", "--format=%s", ultimo)
    return f"{cuantos} cambio{'s' if cuantos != '1' else ''}; el último: «{titulo}»"


def _git(repositorio: Path, *argumentos: str) -> str:
    resultado = subprocess.run(
        ["git", "-C", str(repositorio), *argumentos], capture_output=True, text=True, check=False
    )
    return resultado.stdout.strip() if resultado.returncode == 0 else ""


# --- Instalar -------------------------------------------------------------------------


def instalar(repositorio: Path, avisar: Avisar = print) -> Instalada:
    """Instala (o actualiza a) lo que hay en `repositorio`. Tarda unos minutos."""
    uv = shutil.which("uv") or str(Path.home() / ".local/bin/uv")
    if not Path(uv).exists():
        raise NoSePudoInstalar("Hace falta uv para instalar: https://docs.astral.sh/uv/")
    if not (repositorio / "uv.lock").is_file():
        raise NoSePudoInstalar(f"{repositorio} no parece el repositorio de Ce.Ce (falta uv.lock).")

    commit = _git(repositorio, "rev-parse", "HEAD") or "sin-git"
    con_cambios = bool(_git(repositorio, "status", "--porcelain", "--untracked-files=no"))
    if con_cambios:
        avisar("Ojo: el repositorio tiene cambios sin confirmar; se instalan igual.")

    base = carpeta()
    python = _copiar_python(uv, base, avisar)
    nombre = f"{datetime.now():%Y%m%d-%H%M%S}-{commit[:8]}"
    version = base / "versiones" / nombre
    venv = version / "venv"
    version.parent.mkdir(parents=True, exist_ok=True)
    try:
        avisar("Creando el entorno…")
        _correr([str(python), "-m", "venv", str(venv)])
        avisar("Instalando las dependencias (las de uv.lock)…")
        with tempfile.TemporaryDirectory() as temporal:
            requisitos = Path(temporal) / "requisitos.txt"
            _correr(
                [
                    uv,
                    "export",
                    "--frozen",
                    "--no-dev",
                    "--no-emit-project",
                    "--no-hashes",
                    "--quiet",
                    "-o",
                    str(requisitos),
                ],
                cwd=repositorio,
            )
            _pip(
                [uv, "pip", "install", "--quiet", "--python", str(venv / "bin/python"),
                 "-r", str(requisitos)],
                avisar,
            )  # fmt: skip
        avisar("Instalando Ce.Ce…")
        _pip(
            [uv, "pip", "install", "--quiet", "--no-deps", "--reinstall-package", "ce-ce",
             "--python", str(venv / "bin/python"), str(repositorio)],
            avisar,
        )  # fmt: skip
        _correr([str(venv / "bin/python"), "-c", "import ce_ce.app"])  # que arranque de verdad
    except NoSePudoInstalar:
        shutil.rmtree(version, ignore_errors=True)
        raise

    _apuntar(base / "actual", version)
    datos = Instalada(
        VERSION, commit, repositorio.resolve(), datetime.now().isoformat(), con_cambios
    )
    _marca().write_text(
        json.dumps(
            {
                "version": datos.version,
                "commit": datos.commit,
                "repositorio": str(datos.repositorio),
                "fecha": datos.fecha,
                "con_cambios": datos.con_cambios,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    _integrar_con_el_escritorio(base)
    _limpiar_versiones_viejas(base, version)
    avisar(f"Listo: {NOMBRE_ASISTENTE} {VERSION} ({commit[:8]}) instalada en {base}.")
    return datos


def _copiar_python(uv: str, base: Path, avisar: Avisar) -> Path:
    """Una copia propia del Python de uv: así lo instalado no depende de uv."""
    origen = subprocess.run(
        [uv, "python", "find", "--no-project", PYTHON], capture_output=True, text=True, check=False
    ).stdout.strip()
    if not origen:
        avisar(f"Bajando Python {PYTHON} con uv…")
        _correr([uv, "python", "install", PYTHON])
        origen = subprocess.run(
            [uv, "python", "find", "--no-project", PYTHON],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
    raiz = Path(origen).resolve().parent.parent
    destino = base / raiz.name.removesuffix("-linux-x86_64-gnu").replace("cpython-", "python-")
    ejecutable = destino / "bin" / f"python{PYTHON}"
    if not ejecutable.exists():
        avisar(f"Copiando Python ({raiz.name})…")
        base.mkdir(parents=True, exist_ok=True)
        temporal = destino.with_name(destino.name + ".copiando")
        shutil.rmtree(temporal, ignore_errors=True)
        shutil.copytree(raiz, temporal, symlinks=True)
        temporal.rename(destino)
    return ejecutable


def _apuntar(enlace: Path, destino: Path) -> None:
    """Cambia un enlace de una sola vez: nunca hay un momento sin él."""
    temporal = enlace.with_name(enlace.name + ".nuevo")
    temporal.unlink(missing_ok=True)
    temporal.symlink_to(destino)
    os.replace(temporal, enlace)


def _integrar_con_el_escritorio(base: Path) -> None:
    lanzador().parent.mkdir(parents=True, exist_ok=True)
    _apuntar(lanzador(), base / "actual/venv/bin/ce-ce")
    icono().parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(icono_del_paquete(), icono())
    escritorio().parent.mkdir(parents=True, exist_ok=True)
    escritorio().write_text(contenido_del_escritorio(str(lanzador())), encoding="utf-8")
    for comando in (
        ["update-desktop-database", str(escritorio().parent)],
        ["gtk-update-icon-cache", "--quiet", "--ignore-theme-index", str(icono().parents[3])],
    ):
        if shutil.which(comando[0]):
            subprocess.run(comando, capture_output=True, check=False)


def contenido_del_escritorio(comando: str) -> str:
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={NOMBRE_ASISTENTE}\n"
        "GenericName=Asistente personal\n"
        "Comment=Asistente por voz y por escrito, con un modelo de IA local\n"
        f"Exec={comando}\n"
        f"Icon={APP_ID}\n"
        "Terminal=false\n"
        "Categories=Utility;GTK;\n"
        "Keywords=asistente;voz;jarvis;cece;ia;\n"
        "StartupNotify=true\n"
        "DBusActivatable=false\n"
    )


def _limpiar_versiones_viejas(base: Path, actual: Path) -> None:
    versiones = sorted((base / "versiones").iterdir(), key=lambda p: p.name)
    for vieja in versiones[:-VERSIONES_A_CONSERVAR]:
        if vieja != actual:
            shutil.rmtree(vieja, ignore_errors=True)


def _pip(comando: list[str], avisar: Avisar) -> None:
    """Primero sin internet, con lo que uv ya tiene guardado: actualizar no
    tiene por qué depender de la red. Un corte de conexión con pypi.org hizo
    fallar una actualización sin ninguna dependencia nueva (26/09/2026). Si
    falta algo, se busca en internet."""
    try:
        _correr([*comando, "--offline"])
    except NoSePudoInstalar:
        avisar("Buscando en internet lo que no estaba guardado…")
        _correr(comando)


def _correr(comando: list[str], cwd: Path | None = None) -> None:
    resultado = subprocess.run(comando, capture_output=True, text=True, cwd=cwd, check=False)
    if resultado.returncode != 0:
        detalle = (resultado.stderr or resultado.stdout).strip()[-800:]
        raise NoSePudoInstalar(f"Falló «{' '.join(comando[:3])}…»:\n{detalle}")


# --- Desinstalar ----------------------------------------------------------------------


def desinstalar(borrar_datos: bool = False, borrar_voces: bool = False) -> list[Path]:
    """Saca el programa. Los datos y las voces, sólo si se pide cada cosa.

    La voz propia (`es_AR-cece`) no se puede volver a bajar de ningún lado: por
    eso va aparte y nunca se borra junto con los datos.
    """
    borrado: list[Path] = []
    if lanzador().is_symlink() and comando_instalado() is not None:
        lanzador().unlink()
        borrado.append(lanzador())
    for archivo in (escritorio(), icono()):
        if archivo.exists():
            archivo.unlink()
            borrado.append(archivo)
    if carpeta().exists():
        shutil.rmtree(carpeta())
        borrado.append(carpeta())
    if borrar_datos:
        for ruta in (
            paths.config_dir(),
            paths.historial_db(),
            paths.memoria_db(),
            paths.state_dir(),
            paths.models_dir(),
        ):
            if ruta.is_dir():
                shutil.rmtree(ruta)
                borrado.append(ruta)
            elif ruta.exists():
                ruta.unlink()
                borrado.append(ruta)
    if borrar_voces and paths.voces_dir().exists():
        shutil.rmtree(paths.voces_dir())
        borrado.append(paths.voces_dir())
    return borrado
