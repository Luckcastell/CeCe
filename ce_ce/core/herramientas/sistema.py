"""Las herramientas de la Fase 1: pocas, locales y fáciles de verificar.

Ninguna sale a internet (PLAN.md §11). `mover_a_papelera` está sobre todo para
probar la confirmación con contraseña con algo real y reversible.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.core.herramientas.registro import Registro
from ce_ce.sysint import escritorio

_DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_MESES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)
# Tope de lo que se le devuelve al modelo al listar: una carpeta de descargas
# con miles de archivos llenaría el contexto de un modelo chico.
_MAXIMO_LISTADO = 60


def _fecha_y_hora() -> str:
    # A mano y no con `strftime` para no depender del locale del sistema.
    ahora = datetime.now()
    return (
        f"Hoy es {_DIAS[ahora.weekday()]} {ahora.day} de {_MESES[ahora.month - 1]} "
        f"de {ahora.year}; son las {ahora.hour}:{ahora.minute:02d}."
    )


def _resolver(ruta: str) -> Path:
    """`~` y rutas relativas a la carpeta personal, como las diría una persona."""
    camino = Path(ruta).expanduser()
    if not camino.is_absolute():
        camino = Path.home() / camino
    return camino.resolve()


def _listar_carpeta(ruta: str) -> str:
    carpeta = _resolver(ruta)
    if not carpeta.is_dir():
        return f"No existe la carpeta {carpeta}."
    try:
        entradas = sorted(carpeta.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    except PermissionError:
        return f"No tengo permiso para ver {carpeta}."
    visibles = [p for p in entradas if not p.name.startswith(".")]
    if not visibles:
        return f"La carpeta {carpeta} está vacía."
    lineas = [f"{p.name}/" if p.is_dir() else p.name for p in visibles[:_MAXIMO_LISTADO]]
    sobran = len(visibles) - _MAXIMO_LISTADO
    if sobran > 0:
        lineas.append(f"… y {sobran} más.")
    return f"Contenido de {carpeta}:\n" + "\n".join(lineas)


def _abrir_aplicacion(nombre: str) -> str:
    aplicacion = escritorio.buscar_aplicacion(nombre)
    if aplicacion is None:
        return f"No encontré ninguna aplicación que se llame «{nombre}»."
    escritorio.abrir_aplicacion(aplicacion)
    return f"Abrí {aplicacion.nombre}."


def _mover_a_papelera(ruta: str) -> str:
    camino = _resolver(ruta)
    if not camino.exists():
        return f"No existe {camino}; no se movió nada."
    if camino == Path.home() or camino == Path(camino.anchor):
        return "Me niego a mandar a la papelera la carpeta personal o la raíz del disco."
    escritorio.mover_a_papelera(camino)
    return f"Mandé {camino} a la papelera."


def _describir_papelera(ruta: str) -> str:
    camino = _resolver(ruta)
    tipo = "la carpeta" if camino.is_dir() else "el archivo"
    return f"Mover a la papelera {tipo} {camino}"


FECHA_Y_HORA = Herramienta(
    nombre="fecha_y_hora",
    descripcion="Devuelve la fecha y la hora actuales de la computadora.",
    ejecutar=_fecha_y_hora,
    destructiva=False,
)

LISTAR_CARPETA = Herramienta(
    nombre="listar_carpeta",
    descripcion=(
        "Lista los archivos y carpetas de una carpeta. Las rutas relativas parten "
        "de la carpeta personal (por ejemplo «Descargas»)."
    ),
    parametros=(Parametro("ruta", "string", "La carpeta a listar."),),
    ejecutar=_listar_carpeta,
    destructiva=False,
)

ABRIR_APLICACION = Herramienta(
    nombre="abrir_aplicacion",
    descripcion="Abre una aplicación instalada, buscándola por su nombre (por ejemplo «Firefox»).",
    parametros=(Parametro("nombre", "string", "El nombre de la aplicación."),),
    ejecutar=_abrir_aplicacion,
    destructiva=False,
)

MOVER_A_PAPELERA = Herramienta(
    nombre="mover_a_papelera",
    descripcion=(
        "Manda un archivo o una carpeta a la papelera. Las rutas relativas parten "
        "de la carpeta personal. Requiere que el usuario lo confirme."
    ),
    parametros=(Parametro("ruta", "string", "El archivo o carpeta a mandar a la papelera."),),
    ejecutar=_mover_a_papelera,
    destructiva=True,
    describir=_describir_papelera,
)


def registro_de_fabrica() -> Registro:
    return Registro([FECHA_Y_HORA, LISTAR_CARPETA, ABRIR_APLICACION, MOVER_A_PAPELERA])
