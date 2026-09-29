"""Las herramientas de fábrica: pocas, locales y fáciles de verificar.

Ninguna sale a internet (PLAN.md §11). Crear y leer archivos tienen dos
límites, que valen aunque el modelo pida otra cosa:

- Sólo dentro de la carpeta personal, y nunca en nada oculto (`.config`,
  `.ssh`…): un archivo nuevo en `~/.config/autostart` se ejecutaría solo al
  iniciar la sesión, y eso no es «crear un archivo».
- Crear nunca sobrescribe: si el archivo existe, se avisa y no se toca. Por eso
  no pide contraseña (PLAN.md §6: sobrescribir sí sería destructivo).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from ce_ce.core.cerebro.normalizar import plano
from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.core.herramientas.memoria import herramientas_de_memoria
from ce_ce.core.herramientas.planillas import PlanillaIlegible, es_planilla, leer_planilla
from ce_ce.core.herramientas.registro import Registro
from ce_ce.core.herramientas.vigilar import herramientas_de_vigilancia
from ce_ce.core.memoria import Memoria
from ce_ce.core.vigilancia import Vigilancias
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
# Lo mismo al leer un archivo, en caracteres, y lo máximo que se deja escribir.
_MAXIMO_LECTURA = 8_000
_MAXIMO_ESCRITURA = 100_000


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


class _FueraDeLugar(Exception):
    """La ruta está fuera de la carpeta personal, o toca algo oculto."""


def _dentro_de_casa(camino: Path) -> Path:
    casa = Path.home().resolve()
    if camino != casa and casa not in camino.parents:
        raise _FueraDeLugar(f"Sólo trabajo dentro de la carpeta personal, y {camino} no lo está.")
    partes = camino.relative_to(casa).parts
    if any(parte.startswith(".") for parte in partes):
        raise _FueraDeLugar(f"No toco archivos ni carpetas ocultos ({camino}).")
    return camino


def _resumen(texto: str, largo: int = 60) -> str:
    """El contenido tal cual se escribió, para verlo en la transcripción.

    El modelo a veces cambia lo que se le dictó («holas que tal» por «hola que
    tal»): mostrarlo es la forma de darse cuenta en el momento.
    """
    plano = " ".join(texto.split())
    return plano if len(plano) <= largo else plano[: largo - 1] + "…"


def _crear_archivo(ruta: str, contenido: str) -> str:
    camino = _resolver(ruta)
    try:
        _dentro_de_casa(camino)
    except _FueraDeLugar as motivo:
        return f"No lo creé. {motivo}"
    if camino.exists():
        return f"Ya existe {camino}; no lo sobrescribo. Usá otro nombre."
    if not camino.parent.is_dir():
        return f"No existe la carpeta {camino.parent}; no creé nada."
    if len(contenido) > _MAXIMO_ESCRITURA:
        return "El contenido es demasiado largo; no creé nada."
    # «x»: si alguien lo crea entre la comprobación y la escritura, falla en
    # vez de pisarlo.
    with camino.open("x", encoding="utf-8") as archivo:
        archivo.write(contenido)
    return f"Creé {camino} con {len(contenido)} caracteres."


def _leer_archivo(ruta: str, contiene: str = "") -> str:
    camino = _resolver(ruta)
    try:
        _dentro_de_casa(camino)
    except _FueraDeLugar as motivo:
        return f"No lo leí. {motivo}"
    if not camino.is_file():
        return f"No existe el archivo {camino}."
    try:
        # Una planilla, como texto: sin esto, Cece pedía la terminal (unzip | sed).
        texto = leer_planilla(camino) if es_planilla(camino) else camino.read_text(encoding="utf-8")
    except PlanillaIlegible as motivo:
        return str(motivo)
    except UnicodeDecodeError:
        return f"{camino} no es un archivo de texto."
    if not texto:
        return f"{camino} está vacío."
    que = f"Contenido de {camino}"
    if contiene.strip():
        # Como un `grep`, sin la terminal (Cece la pedía para eso, 28/09/2026).
        # Los títulos de las hojas de una planilla quedan, para saber de dónde es.
        buscado = plano(contiene.strip())
        lineas = texto.splitlines()
        elegidas = [x for x in lineas if buscado in plano(x) or x.startswith("Hoja «")]
        cuantas = sum(1 for x in elegidas if not x.startswith("Hoja «"))
        if not cuantas:
            return f"Ninguna línea de {camino} tiene «{contiene.strip()}»."
        texto = "\n".join(elegidas)
        que += f" (sólo las {cuantas} líneas con «{contiene.strip()}», de {len(lineas)})"
    if len(texto) > _MAXIMO_LECTURA:
        faltan = texto[_MAXIMO_LECTURA:].count("\n") + 1
        return (
            f"{que}, CORTADO: son los primeros {_MAXIMO_LECTURA} caracteres y faltan "
            f"{faltan} líneas; para ver sólo lo que interesa, usá «contiene»:\n"
            + texto[:_MAXIMO_LECTURA]
        )
    return f"{que}:\n{texto}"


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
    # Lo que de verdad pasó, para que no lo invente: el modelo dijo «ya está
    # abierto» de un Spotify que estaba cerrado (24/09/2026).
    ya_abierta = _esta_abierta(aplicacion.nombre)
    escritorio.abrir_aplicacion(aplicacion)
    if ya_abierta:
        return f"{aplicacion.nombre} ya estaba abierta: la traje al frente."
    # «Ya está abierto» suena a que ya lo estaba, y así lo entendió el usuario.
    return (
        f"Abrí {aplicacion.nombre}; tarda unos segundos en aparecer. Decí «Abrí "
        f"{aplicacion.nombre}», no «ya está abierto» (suena a que ya lo estaba)."
    )


def _esta_abierta(nombre: str) -> bool:
    try:
        from ce_ce.sysint.equipo import aplicaciones_abiertas

        return any(a.nombre == nombre for a in aplicaciones_abiertas())
    except Exception:
        return False


def _comprobar_papelera(ruta: str) -> str | None:
    camino = _resolver(ruta)
    if not camino.exists():
        return f"No existe {camino}; no se movió nada."
    if camino == Path.home() or camino == Path(camino.anchor):
        return "Me niego a mandar a la papelera la carpeta personal o la raíz del disco."
    return None


def _mover_a_papelera(ruta: str) -> str:
    problema = _comprobar_papelera(ruta)
    if problema:
        return problema
    camino = _resolver(ruta)
    escritorio.mover_a_papelera(camino)
    return f"Mandé {camino} a la papelera."


def _describir_papelera(ruta: str) -> str:
    camino = _resolver(ruta)
    tipo = "la carpeta" if camino.is_dir() else "el archivo"
    return f"Mover a la papelera {tipo} {camino}"


FECHA_Y_HORA = Herramienta(
    nombre="fecha_y_hora",
    descripcion=(
        "La fecha y la hora de esta computadora. Usala siempre que pregunten la hora, el "
        "día o la fecha: no los sabés de memoria. Contestá sólo lo que preguntaron: si es "
        "la hora, sólo la hora. Para la hora de otro país o ciudad, usá hora_en."
    ),
    ejecutar=_fecha_y_hora,
    destructiva=False,
    # «¿Qué día es hoy?» lo contestaba de memoria, y mal («viernes» un lunes, 24/09/2026).
    # Sin «en…» detrás: «¿qué hora es en España?» es hora_en, y con el disparador
    # suelto el agente le borraba la respuesta buena para insistir con el reloj
    # de acá (24/09/2026, contestaba la fecha).
    disparadores=(
        r"\bque (dia|hora|fecha) (es|son|estamos)\b(?! (en|por|alla)\b)",
        r"\bque dia\b.*\bhoy\b",
    ),
    describir=lambda: "Mirar la fecha y la hora",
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
    describir=lambda ruta: f"Listar la carpeta {_resolver(ruta)}",
)

ABRIR_APLICACION = Herramienta(
    nombre="abrir_aplicacion",
    descripcion=(
        "Abre una aplicación instalada, buscándola por su nombre (por ejemplo «Firefox», "
        "«calculadora», «terminal»)."
    ),
    parametros=(Parametro("nombre", "string", "El nombre de la aplicación."),),
    ejecutar=_abrir_aplicacion,
    destructiva=False,
    disparadores=(r"\babri(me|lo|la|los|las)?\b",),
    describir=lambda nombre: f"Abrir «{nombre}»",
)

CREAR_ARCHIVO = Herramienta(
    nombre="crear_archivo",
    descripcion=(
        "Crea un archivo de texto nuevo con el contenido indicado. Las rutas "
        "relativas parten de la carpeta personal (por ejemplo «Descargas/notas.txt»). "
        "Nunca sobrescribe: si ya existe, avisa."
    ),
    parametros=(
        Parametro("ruta", "string", "El archivo a crear, con su nombre."),
        Parametro("contenido", "string", "El texto que va adentro."),
    ),
    ejecutar=_crear_archivo,
    destructiva=False,
    disparadores=(r"\bcrea(me|lo|la)?\b", r"\bhace(me)? un archivo\b"),
    describir=lambda ruta, contenido: (
        f"Crear el archivo {_resolver(ruta)} con «{_resumen(contenido)}»"
    ),
)

LEER_ARCHIVO = Herramienta(
    nombre="leer_archivo",
    descripcion=(
        "Lee un archivo de texto, o una planilla (.ods, .xlsx, .csv: fila por fila, con "
        "las celdas separadas por « | »), y devuelve lo que dice. Las rutas relativas "
        "parten de la carpeta personal."
    ),
    parametros=(
        Parametro("ruta", "string", "El archivo a leer."),
        Parametro(
            "contiene",
            "string",
            "Sólo las líneas o filas que tienen este texto (como «@» para las que tienen "
            "mail), si no hace falta todo.",
            False,
        ),
    ),  # fmt: skip
    ejecutar=_leer_archivo,
    destructiva=False,
    describir=lambda ruta, contiene="": (
        f"Leer el archivo {_resolver(ruta)}"
        + (f" (sólo lo que tiene «{contiene}»)" if contiene.strip() else "")
    ),
)

MOVER_A_PAPELERA = Herramienta(
    nombre="mover_a_papelera",
    descripcion=(
        "Borra un archivo o una carpeta mandándolo a la papelera. Usala cuando pidan "
        "borrar, eliminar, tirar o mandar a la papelera. Las rutas relativas parten "
        "de la carpeta personal. Requiere que el usuario lo confirme."
    ),
    parametros=(Parametro("ruta", "string", "El archivo o carpeta a mandar a la papelera."),),
    ejecutar=_mover_a_papelera,
    destructiva=True,
    disparadores=(
        r"\b(elimin|borr|tir)a(lo|la|los|las)?\b",
        r"\b(manda|pasa|move|tira)(lo|la|los|las)?\b.*\bpapelera\b",
    ),
    describir=_describir_papelera,
    comprobar=_comprobar_papelera,
)


def registro_de_fabrica(
    memoria: Memoria | None = None, vigilancias: Vigilancias | None = None
) -> Registro:
    """Las de fábrica; con una memoria, también recordar y los recordatorios; con
    vigilancias, «avisame cuando termine»."""
    return Registro(
        [
            FECHA_Y_HORA,
            LISTAR_CARPETA,
            ABRIR_APLICACION,
            CREAR_ARCHIVO,
            LEER_ARCHIVO,
            MOVER_A_PAPELERA,
            *(herramientas_de_memoria(memoria) if memoria is not None else []),
            *(herramientas_de_vigilancia(vigilancias) if vigilancias is not None else []),
        ]
    )
