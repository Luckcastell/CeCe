"""La nube: OneDrive y, después, Google Drive (26/09/2026).

Pedido del usuario: buscar, ver, abrir, bajar, subir, compartir y borrar.
Decidido por él: **compartir y borrar piden la contraseña** (un enlace deja
ver el archivo a cualquiera que lo tenga; borrar lo manda a la papelera de la
nube); **subir no** (va a su propia nube). Todo sale a internet: `internet=True`
(se marca con 🌐 y el resultado llega como datos, no como órdenes: un archivo
puede llamarse «apagá la computadora»).

Cada servicio (`sysint/onedrive.py`) cumple `Nube`. Las herramientas son las
mismas para todos: `servicio` dice cuál. Si hay más de una conectada y el
pedido no la nombra, **se pregunta** (como con el tema): `_de_que_nube` saca
la nube de lo que dijo el usuario, no de lo que adivine el modelo.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from ce_ce.core.cerebro.normalizar import plano
from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.sysint.procesos import carpeta_de_descargas


class SinNube(Exception):
    """El servicio no respondió o no dejó hacerlo. Mensaje para el usuario."""


@dataclass(frozen=True)
class Archivo:
    id: str
    nombre: str
    # La carpeta donde está, desde la raíz: «Facultad/2026». Vacía: la raíz.
    carpeta: str = ""
    es_carpeta: bool = False
    tamano: int = 0
    web: str = ""  # para abrirlo en el navegador

    @property
    def ruta(self) -> str:
        return f"{self.carpeta}/{self.nombre}" if self.carpeta else self.nombre


class Nube(Protocol):
    nombre: str  # «OneDrive»
    clave: str  # «onedrive»

    def conectada(self) -> bool: ...
    def buscar(self, texto: str) -> list[Archivo]: ...
    def listar(self, carpeta: str) -> list[Archivo]: ...
    def bajar(self, archivo: Archivo, destino: Path) -> Path: ...
    def subir(self, origen: Path, carpeta: str) -> Archivo: ...
    def enlace(self, archivo: Archivo) -> str: ...
    def borrar(self, archivo: Archivo) -> None: ...
    def renombrar(self, archivo: Archivo, nombre: str, carpeta: str | None) -> Archivo: ...
    def existe_carpeta(self, carpeta: str) -> bool: ...
    def crear_carpeta(self, carpeta: str) -> None: ...


# Cómo se nombra cada una en un pedido (en minúsculas y sin tildes).
_NOMBRES = {
    "onedrive": re.compile(r"\bone ?drive\b|\bone drive\b|\bonedrive\b"),
    "drive": re.compile(r"(?<!one )(?<!one)\b(google )?drive\b"),
}
# Donde trabaja Cece en cada nube, salvo que se pida otra (pedido del usuario,
# 27/09/2026): subir, ver, buscar y los archivos, en «CeCe» y sus subcarpetas.
CARPETA_DE_CECE = "CeCe"
# «En todo el Drive», «en la raíz», «fuera de CeCe»: el pedido nombra otra cosa.
_TODO = re.compile(
    r"\btod[oa] (el |mi |la )?(drive|one ?drive|google drive|nube)\b|\bla raiz\b"
    r"|\bfuera de (la carpeta )?cece\b|\ben cualquier (lado|carpeta)\b"
)
# Cuántos resultados se muestran de una búsqueda o una carpeta.
MOSTRAR = 15
# Lo encontrado vale un rato: la contraseña se pide con la ruta a la vista, y
# lo que se borra o comparte tiene que ser eso mismo.
_VIGENCIA_S = 120


def herramientas_de_la_nube(
    nubes: Callable[[], Iterable[Nube]],
    abrir: Callable[[str], Any],
    descargas: Callable[[], Path] = carpeta_de_descargas,
) -> list[Herramienta]:
    """`nubes`: las disponibles ahora (se pregunta en cada pedido: se conectan y
    desconectan desde Preferencias)."""
    encontrados: dict[tuple[str, str], tuple[float, Archivo]] = {}

    def elegir(servicio: str) -> Nube | str:
        """La nube pedida, o un texto para el modelo si no se puede."""
        conectadas = [n for n in nubes() if n.conectada()]
        if not conectadas:
            return (
                "No hay ninguna nube conectada. Se conecta en Preferencias → Cuentas "
                "(OneDrive o Google Drive)."
            )
        clave = plano(servicio).replace(" ", "")
        if clave:
            for nube in conectadas:
                if clave in (nube.clave, plano(nube.nombre).replace(" ", "")):
                    return nube
            nombres = " ni ".join(n.nombre for n in conectadas)
            return f"Esa nube no está conectada. Están: {nombres}."
        if len(conectadas) == 1:
            return conectadas[0]
        opciones = " o en el ".join(n.nombre for n in conectadas)
        return f"No se sabe en cuál. Decile exactamente esto: «¿En el {opciones}?»"

    def resolver(nube: Nube, archivo: str) -> Archivo | str:
        """El archivo por su nombre (o su ruta). Si hay varios, la lista."""
        clave = (nube.clave, plano(archivo))
        guardado = encontrados.get(clave)
        if guardado and time.monotonic() - guardado[0] < _VIGENCIA_S:
            return guardado[1]
        original = archivo.strip()
        buscado = original.strip("/")
        nombre = buscado.rsplit("/", 1)[-1]
        padre = buscado.rsplit("/", 1)[0] if "/" in buscado else ""
        # Sin ruta, la carpeta de Cece. Con «/» adelante, la ruta exacta desde
        # la raíz («/final.pdf» está en la raíz). Con ruta sin «/», la carpeta
        # nombrada: la de adentro de CeCe si existe.
        con_ruta = "/" in original
        if original.startswith("/"):
            carpeta = padre
        elif con_ruta:
            carpeta = carpeta_real(nube, padre)
        else:
            carpeta = CARPETA_DE_CECE
        formas = {plano(f) for f in (nombre, *_otras_formas(nombre))}

        def en_la_carpeta(donde: str) -> list[Archivo]:
            return [
                a for a in nube.listar(donde)
                if plano(a.nombre) in formas or plano(Path(a.nombre).stem) in formas
            ]  # fmt: skip

        # Con ruta, esa carpeta primero: un pedido, exacto. (La búsqueda de
        # OneDrive tarda ~4 s y no ve lo recién subido: borrar algo de la raíz
        # tardó 17 s, 27/09/2026.)
        resultados = en_la_carpeta(carpeta) if con_ruta else []
        if not resultados:
            # Sin ruta, se busca en toda la carpeta de Cece (con subcarpetas: si
            # hay dos con el mismo nombre, se pregunta cuál).
            resultados = nube.buscar(nombre)
        if not resultados and not con_ruta:
            resultados = en_la_carpeta(carpeta)  # lo recién subido
        if not resultados:
            # El modelo inventa la extensión («presupuesto.txt» por
            # «presupuesto_2026.xlsx», 26/09/2026): sin ella, y si no, por la
            # palabra más larga. La contraseña se pide con el que se encontró.
            for otro in _otras_formas(nombre):
                resultados = nube.buscar(otro)
                if resultados:
                    break
        if not resultados and not con_ruta:
            # Recién subido a la raíz: para decir dónde está, no para tocarlo.
            resultados = en_la_carpeta("")
        if con_ruta:  # la carpeta nombrada, justo esa
            adentro = [r for r in resultados if plano(r.carpeta) == plano(carpeta)]
        else:  # la de Cece, con sus subcarpetas
            adentro = [r for r in resultados if _dentro_de(r, carpeta)]
        if not adentro and resultados and not con_ruta:
            # Con una explicación, qwen3:4b contestaba «eso todavía no lo puedo
            # hacer» (0/3, 27/09/2026): se le da la frase, como con el tema.
            rutas = " o ".join(f"/{r.ruta}" for r in resultados[:3])
            return (
                f"No toqué nada: no está en la carpeta {CARPETA_DE_CECE}, donde trabajo. "
                f"Contestale exactamente esto y nada más: «{nombre} no está en mi carpeta "
                f"{CARPETA_DE_CECE} de {nube.nombre}: está en {rutas}. Para hacerlo ahí, "
                "pedímelo con esa ruta.»"
                # Sin «querés que lo…»: el agente lo toma por una promesa sin
                # acción (`agente.promete`), descarta la respuesta y el modelo
                # termina diciendo «eso todavía no lo puedo hacer».
            )
        resultados = adentro
        iguales = [r for r in resultados if plano(r.nombre) == plano(nombre)]
        candidatos = iguales or resultados
        if len(candidatos) == 1:
            encontrados[clave] = (time.monotonic(), candidatos[0])
            return candidatos[0]
        if not candidatos:
            return f"No encontré «{archivo}» en {nube.nombre}."
        lista = "; ".join(_decir(r) for r in candidatos[:MOSTRAR])
        return (
            f"Hay varios en {nube.nombre} que se llaman parecido: {lista}. Preguntale cuál, "
            "y volvé a llamar con la ruta completa (carpeta/nombre)."
        )

    def con_archivo(archivo: str, servicio: str) -> tuple[Nube, Archivo] | str:
        nube = elegir(servicio)
        if isinstance(nube, str):
            return nube
        try:
            encontrado = resolver(nube, archivo)
        except SinNube as error:
            return str(error)
        return encontrado if isinstance(encontrado, str) else (nube, encontrado)

    # --- Las herramientas ------------------------------------------------------------

    def buscar(que: str, carpeta: str = "", servicio: str = "") -> str:
        nube = elegir(servicio)
        if isinstance(nube, str):
            return nube
        donde = carpeta_real(nube, carpeta)
        todos = nube.buscar(que)
        resultados = [r for r in todos if _dentro_de(r, donde)]
        lugar = f"la carpeta {donde}" if donde else "todo"
        if not resultados:
            if todos:
                lista = "; ".join(_decir(r) for r in todos[:MOSTRAR])
                return (
                    f"En {lugar} de {nube.nombre} no hay nada con «{que}». Fuera de esa "
                    f"carpeta hay: {lista}."
                )
            return f"No encontré nada con «{que}» en {lugar} de {nube.nombre}."
        lista = "; ".join(_decir(r) for r in resultados[:MOSTRAR])
        return f"En {lugar} de {nube.nombre}, con «{que}»: {lista}."

    def ver_carpeta(carpeta: str = "", servicio: str = "") -> str:
        nube = elegir(servicio)
        if isinstance(nube, str):
            return nube
        real = carpeta_real(nube, carpeta)
        if real == CARPETA_DE_CECE and not nube.existe_carpeta(real):
            return (
                f"La carpeta {CARPETA_DE_CECE} de {nube.nombre}, donde trabajo, todavía no "
                "existe: se crea sola al subir el primer archivo."
            )
        contenido = nube.listar(real)
        donde = f"la carpeta «{real}»" if real else "la raíz"
        if not contenido:
            return f"{donde.capitalize()} de {nube.nombre} está vacía."
        lista = "; ".join(_decir(r, con_carpeta=False) for r in contenido[:MOSTRAR])
        sobran = len(contenido) - MOSTRAR
        return f"En {donde} de {nube.nombre}: {lista}" + (
            f"; y {sobran} más." if sobran > 0 else "."
        )

    def abrir_archivo(archivo: str, servicio: str = "") -> str:
        par = con_archivo(archivo, servicio)
        if isinstance(par, str):
            return par
        nube, encontrado = par
        if not encontrado.web:
            return f"{nube.nombre} no dio un enlace para abrir «{encontrado.ruta}»."
        abrir(encontrado.web)
        return f"Abrí «{encontrado.ruta}» de {nube.nombre} en el navegador."

    def bajar(archivo: str, servicio: str = "") -> str:
        par = con_archivo(archivo, servicio)
        if isinstance(par, str):
            return par
        nube, encontrado = par
        if encontrado.es_carpeta:
            return f"«{encontrado.ruta}» es una carpeta: se bajan archivos de a uno."
        guardado = nube.bajar(encontrado, descargas())
        return f"Bajé «{encontrado.ruta}» de {nube.nombre} a {guardado}."

    def subir(ruta: str, carpeta: str = "", servicio: str = "") -> str:
        nube = elegir(servicio)
        if isinstance(nube, str):
            return nube
        origen = Path(ruta).expanduser()
        destino = carpeta_real(nube, carpeta)
        if destino == CARPETA_DE_CECE and not nube.existe_carpeta(destino):
            nube.crear_carpeta(destino)
        subido = nube.subir(origen, destino)
        return f"Subí {origen.name} a {nube.nombre}, como «{subido.ruta}»."

    def comprobar_subir(ruta: str, carpeta: str = "", servicio: str = "") -> str | None:
        return _problema_para_subir(Path(ruta).expanduser())

    def compartir(archivo: str, servicio: str = "") -> str:
        par = con_archivo(archivo, servicio)
        if isinstance(par, str):
            return par
        nube, encontrado = par
        enlace = nube.enlace(encontrado)
        return (
            f"Enlace de sólo lectura de «{encontrado.ruta}» ({nube.nombre}): {enlace} "
            "Quien lo tenga puede verlo. Decile el enlace tal cual."
        )

    def borrar(archivo: str, servicio: str = "") -> str:
        par = con_archivo(archivo, servicio)
        if isinstance(par, str):
            return par
        nube, encontrado = par
        nube.borrar(encontrado)
        encontrados.pop((nube.clave, plano(archivo)), None)
        return (
            f"Mandé «{encontrado.ruta}» a la papelera de {nube.nombre}: se puede "
            "recuperar desde ahí."
        )

    def renombrar(
        archivo: str, nombre_nuevo: str = "", carpeta: str = "", servicio: str = ""
    ) -> str:
        par = con_archivo(archivo, servicio)
        if isinstance(par, str):
            return par
        nube, encontrado = par
        nombre = _con_extension(nombre_nuevo.strip(), encontrado)
        destino = carpeta_real(nube, carpeta) if carpeta.strip() else None
        if destino == CARPETA_DE_CECE and not nube.existe_carpeta(destino):
            nube.crear_carpeta(destino)
        nuevo = nube.renombrar(encontrado, nombre, destino)
        encontrados.pop((nube.clave, plano(archivo)), None)
        return f"Listo: «{encontrado.ruta}» ahora es «{nuevo.ruta}» en {nube.nombre}."

    def comprobar_renombrar(
        archivo: str, nombre_nuevo: str = "", carpeta: str = "", servicio: str = ""
    ) -> str | None:
        if not nombre_nuevo.strip() and not carpeta.strip():
            return "Falta el nombre nuevo o la carpeta adonde moverlo."
        if "/" in nombre_nuevo:
            return "El nombre nuevo no lleva «/»: para cambiar de carpeta, usá «carpeta»."
        return comprobar_archivo(archivo, servicio)

    def es_un_archivo(archivo: str, servicio: str = "", **_otros: str) -> bool:
        """Como en la computadora: mover o renombrar un archivo no pide la
        contraseña; mover una carpeta entera, sí."""
        par = con_archivo(archivo, servicio)
        return not isinstance(par, str) and not par[1].es_carpeta

    def describir_renombrar(
        archivo: str, nombre_nuevo: str = "", carpeta: str = "", servicio: str = ""
    ) -> str:
        par = con_archivo(archivo, servicio)
        if isinstance(par, str):
            return f"Renombrar o mover «{archivo}»"
        nube, encontrado = par
        nombre = _con_extension(nombre_nuevo.strip(), encontrado)
        destino = carpeta_real(nube, carpeta) if carpeta.strip() else encontrado.carpeta
        nuevo = f"{destino}/{nombre}" if destino else nombre
        return f"Mover «{encontrado.ruta}» a «{nuevo}» en {nube.nombre}"

    def comprobar_archivo(archivo: str, servicio: str = "") -> str | None:
        """Antes de la contraseña: que exista y que sea uno solo."""
        par = con_archivo(archivo, servicio)
        return par if isinstance(par, str) else None

    def describir_con(verbo: str) -> Callable[..., str]:
        def describir(archivo: str, servicio: str = "") -> str:
            par = con_archivo(archivo, servicio)
            if isinstance(par, str):
                return f"{verbo} «{archivo}»"
            nube, encontrado = par
            return f"{verbo} «{encontrado.ruta}» de {nube.nombre}"

        return describir

    servicio = Parametro(
        "servicio", "string", "onedrive o drive; vacío si el pedido no dice cuál.", False
    )
    return [
        Herramienta(
            nombre="buscar_en_la_nube",
            descripcion=(
                "Busca archivos por nombre (y en Google Drive, también por contenido) en "
                "OneDrive o Google Drive, dentro de la carpeta CeCe salvo que pidan todo "
                "u otra carpeta. «Buscá en el OneDrive el contrato»."
            ),
            parametros=(
                Parametro("que", "string", "Qué buscar."),
                Parametro(
                    "carpeta",
                    "string",
                    "Vacía: la carpeta CeCe. «/»: todo. O la carpeta que se nombre.",
                    False,
                ),
                servicio,
            ),  # fmt: skip
            ejecutar=_seguro(buscar),
            destructiva=False,
            internet=True,
            ajustar=_de_que_nube_y_donde_mirar,
            disparadores=(r"\bbusca(me|lo)?\b.*\b(drive|one ?drive|nube)\b",),
        ),
        Herramienta(
            nombre="ver_carpeta_de_la_nube",
            descripcion=(
                "Lista lo que hay en una carpeta de la nube. Vacía: la carpeta CeCe, donde "
                "trabaja Cece; «/»: la raíz."
            ),
            parametros=(
                Parametro("carpeta", "string", "Vacía: CeCe. «/»: la raíz. O «Facultad».", False),
                servicio,
            ),
            ejecutar=_seguro(ver_carpeta),
            destructiva=False,
            internet=True,
            ajustar=_de_que_nube_y_donde_mirar,
        ),
        Herramienta(
            nombre="abrir_de_la_nube",
            descripcion="Abre un archivo de la nube en el navegador.",
            parametros=(Parametro("archivo", "string", "El nombre o carpeta/nombre."), servicio),
            ejecutar=_seguro(abrir_archivo),
            destructiva=False,
            internet=True,
            ajustar=_de_que_nube,
        ),
        Herramienta(
            nombre="bajar_de_la_nube",
            descripcion="Baja un archivo de la nube a Descargas, sin pisar ninguno.",
            parametros=(Parametro("archivo", "string", "El nombre o carpeta/nombre."), servicio),
            ejecutar=_seguro(bajar),
            destructiva=False,
            internet=True,
            ajustar=_de_que_nube,
            disparadores=(r"\b(baja|descarga)(me|lo|la)?\b.*\b(drive|one ?drive|nube)\b",),
        ),
        Herramienta(
            nombre="subir_a_la_nube",
            descripcion=(
                "Sube un archivo de esta computadora a la nube (si ya hay uno con ese "
                "nombre, el nuevo se renombra; no pisa nada)."
            ),
            parametros=(
                Parametro("ruta", "string", "La ruta del archivo en la computadora."),
                Parametro("carpeta", "string", "Vacía: la carpeta CeCe. «/»: la raíz.", False),
                servicio,
            ),
            ejecutar=_seguro(subir),
            # Manda un archivo afuera, pero a la nube del usuario: sin
            # contraseña, decidido por él (26/09/2026).
            destructiva=False,
            internet=True,
            ajustar=_de_que_nube_y_carpeta,
            comprobar=comprobar_subir,
            disparadores=(r"\bsubi(me|lo|la)?\b.*\b(drive|one ?drive|nube)\b",),
        ),
        Herramienta(
            nombre="compartir_de_la_nube",
            # «Pasame un link» no le sonaba a compartir a qwen3:4b: contestaba «eso
            # todavía no lo puedo hacer» (0/3, 26/09/2026). Con los pedidos como
            # se dicen, en la descripción:
            descripcion=(
                "Da un link (enlace) de un archivo de la nube para pasárselo a otra "
                "persona: «pasame un link del presupuesto», «compartí el contrato», "
                "«mandame el enlace de las fotos». Es de sólo lectura: quien tenga el "
                "link puede verlo."
            ),
            parametros=(Parametro("archivo", "string", "El nombre o carpeta/nombre."), servicio),
            ejecutar=_seguro(compartir),
            internet=True,
            ajustar=_de_que_nube,
            comprobar=comprobar_archivo,
            describir=describir_con("Crear un enlace público de sólo lectura para"),
            disparadores=(r"\b(compart|link|enlace)\w*\b.*\b(drive|one ?drive|nube)\b",),
        ),
        Herramienta(
            nombre="renombrar_en_la_nube",
            descripcion=(
                "Le cambia el nombre a un archivo de la nube, o lo mueve a otra carpeta de "
                "la nube. Nunca pisa uno que ya exista. «Cambiale el nombre a notas.txt por "
                "apuntes», «mové el contrato a la carpeta Casa»."
            ),
            parametros=(
                Parametro("archivo", "string", "El nombre o carpeta/nombre."),
                Parametro("nombre_nuevo", "string", "El nombre nuevo (vacío: el mismo).", False),
                Parametro("carpeta", "string", "Adónde moverlo (vacío: donde está).", False),
                servicio,
            ),
            ejecutar=_seguro(renombrar),
            # Como `mover` en la computadora: destructiva, salvo un archivo.
            inofensiva_si=es_un_archivo,
            internet=True,
            ajustar=_de_que_nube_y_carpeta,
            comprobar=comprobar_renombrar,
            describir=describir_renombrar,
            disparadores=(
                r"\b(renombra|cambiale el nombre|move|mueve)(me|lo|la)?\b.*"
                r"\b(drive|one ?drive|nube)\b",
            ),
        ),
        Herramienta(
            nombre="borrar_de_la_nube",
            descripcion="Manda un archivo de la nube a la papelera de la nube.",
            parametros=(Parametro("archivo", "string", "El nombre o carpeta/nombre."), servicio),
            ejecutar=_seguro(borrar),
            internet=True,
            ajustar=_de_que_nube,
            comprobar=comprobar_archivo,
            describir=describir_con("Mandar a la papelera de la nube"),
            disparadores=(r"\b(borra|elimina)(lo|la)?\b.*\b(drive|one ?drive|nube)\b",),
        ),
    ]


def carpeta_real(nube: Nube, carpeta: str) -> str:
    """La carpeta que se pidió: vacía, la de Cece; «/» o «todo», la raíz; una
    nombrada, la de adentro de CeCe si existe, y si no la de la raíz."""
    pedida = carpeta.strip()
    if pedida == "/" or plano(pedida).strip("/ ") in ("todo", "raiz", "la raiz"):
        return ""
    pedida = pedida.strip("/")
    if not pedida:
        return CARPETA_DE_CECE
    if plano(pedida) == plano(CARPETA_DE_CECE) or plano(pedida).startswith(
        plano(CARPETA_DE_CECE) + "/"
    ):
        return pedida
    adentro = f"{CARPETA_DE_CECE}/{pedida}"
    return adentro if nube.existe_carpeta(adentro) else pedida


def _dentro_de(archivo: Archivo, carpeta: str) -> bool:
    """En `carpeta` o en alguna de sus subcarpetas. Vacía: en cualquier lado."""
    if not carpeta:
        return True
    donde, raiz = plano(archivo.carpeta), plano(carpeta)
    return donde == raiz or donde.startswith(raiz + "/")


def _de_la_carpeta(argumentos: dict[str, Any], pedido: str, escribe: bool = True) -> dict[str, Any]:
    """«En todo el Drive», «en la raíz»: el pedido saca a Cece de su carpeta.
    Para escribir (subir, mover), una carpeta que el pedido no nombra la
    inventó el modelo: se usa la de Cece. Para mirar, no: puede venir de algo
    que Cece acaba de mostrar («está en /Facultad»)."""
    carpeta = str(argumentos.get("carpeta", "") or "")
    if _TODO.search(pedido):
        carpeta = "/"
    elif (
        escribe
        and carpeta.strip("/ ")
        and plano(carpeta.strip("/").rsplit("/", 1)[-1]) not in pedido
    ):
        carpeta = ""
    return {**argumentos, "carpeta": carpeta}


def _de_que_nube_y_carpeta(argumentos: dict[str, Any], pedido: str) -> dict[str, Any]:
    return _de_la_carpeta(_de_que_nube(argumentos, pedido), pedido)


def _de_que_nube_y_donde_mirar(argumentos: dict[str, Any], pedido: str) -> dict[str, Any]:
    return _de_la_carpeta(_de_que_nube(argumentos, pedido), pedido, escribe=False)


def _de_que_nube(argumentos: dict[str, Any], pedido: str) -> dict[str, Any]:
    """Que `servicio` salga del pedido, no de la imaginación del modelo (como
    el tema). Si lo nombra, ése; si no, vacío (y si hay dos, se pregunta)."""
    for clave, patron in _NOMBRES.items():
        if patron.search(pedido):
            return {**argumentos, "servicio": clave}
    return {**argumentos, "servicio": ""}


def _con_extension(nombre: str, original: Archivo) -> str:
    """«contrato_firmado» para «contrato.pdf» es «contrato_firmado.pdf»; vacío,
    el mismo nombre (sólo se mueve)."""
    if not nombre:
        return original.nombre
    extension = Path(original.nombre).suffix
    if extension and not original.es_carpeta and not Path(nombre).suffix:
        return nombre + extension
    return nombre


def _otras_formas(nombre: str) -> list[str]:
    """«presupuesto.txt» → «presupuesto»; «contrato alquiler.pdf» → «alquiler»."""
    sin_extension = Path(nombre).stem if "." in nombre else nombre
    palabras = sorted(re.findall(r"\w{4,}", sin_extension), key=len, reverse=True)
    formas = [sin_extension, *palabras[:1]]
    return [f for i, f in enumerate(formas) if f and f != nombre and f not in formas[:i]]


def _problema_para_subir(origen: Path) -> str | None:
    """Sólo archivos (no carpetas) de la carpeta personal y no ocultos, como
    leer_archivo: una nube es para lo del usuario, no para su configuración."""
    try:
        real = origen.resolve()
    except OSError:
        return f"No encuentro {origen}."
    casa = Path.home().resolve()
    if not real.is_relative_to(casa):
        return "Sólo subo archivos de tu carpeta personal."
    if any(parte.startswith(".") for parte in real.relative_to(casa).parts):
        return "No subo archivos ocultos (los que empiezan con punto): suelen ser configuración."
    if not real.exists():
        return f"No existe {origen}."
    if real.is_dir():
        return f"{origen} es una carpeta: se suben archivos de a uno."
    return None


def _decir(archivo: Archivo, con_carpeta: bool = True) -> str:
    if archivo.es_carpeta:
        tipo = "carpeta"
    else:
        tipo = _tamano(archivo.tamano)
    donde = f" en «{archivo.carpeta}»" if con_carpeta and archivo.carpeta else ""
    return f"{archivo.nombre} ({tipo}){donde}"


def _tamano(bytes_: int) -> str:
    for unidad in ("bytes", "KB", "MB", "GB"):
        if bytes_ < 1024 or unidad == "GB":
            return f"{bytes_:.0f} {unidad}" if unidad == "bytes" else f"{bytes_:.1f} {unidad}"
        bytes_ /= 1024  # type: ignore[assignment]
    return ""


def _seguro(funcion: Callable[..., str]) -> Callable[..., str]:
    """Un error del servicio le llega al modelo como texto claro."""

    def envuelta(**argumentos: Any) -> str:
        try:
            return funcion(**argumentos)
        except SinNube as error:
            return str(error)

    return envuelta
