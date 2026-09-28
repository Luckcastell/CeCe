"""Google Drive por su API (v3), con una app propia del usuario (26/09/2026).

Ubuntu 26.04 sacó el Drive de GNOME (`gvfs-backends`: «Drop google backend»),
así que va como Spotify: el usuario crea un proyecto en Google Cloud con un
cliente OAuth «de escritorio», pega el Client ID y el secreto en Preferencias
→ Cuentas, y autoriza en el navegador. El secreto, que en una app de
escritorio no protege nada (lo dice Google), se guarda con el acceso en
`google_drive.json` (0600), no en `config.toml`. El proyecto tiene que estar
«en producción»: «en prueba», Google vence el acceso cada 7 días.

Drive no tiene rutas sino carpetas con padres: la ruta de un archivo
(«Casa/Viejos») se arma subiendo por los padres, con lo ya visto guardado.
Los documentos de Google (Docs, Hojas, Presentaciones) no se bajan: se
exportan a .docx, .xlsx y .pptx.
"""

from __future__ import annotations

import json
import logging
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ce_ce.core import paths
from ce_ce.core.herramientas.nube import Archivo, SinNube
from ce_ce.sysint import oauth

log = logging.getLogger(__name__)

API = "https://www.googleapis.com/drive/v3"
SUBIDAS = "https://www.googleapis.com/upload/drive/v3/files"
SERVICIO = oauth.Servicio(
    nombre="Google Drive",
    autorizar="https://accounts.google.com/o/oauth2/v2/auth",
    token="https://oauth2.googleapis.com/token",
    # Drive completo: el chico («drive.file») sólo ve lo que creó la app, y
    # hay que buscar y tocar lo que el usuario ya tiene.
    permisos="https://www.googleapis.com/auth/drive",
    anfitrion="127.0.0.1",
    # Sin «offline» no da acceso de renovación; «consent», para que lo dé
    # también si ya se había autorizado antes.
    extra=(("access_type", "offline"), ("prompt", "consent")),
)
CARPETA = "application/vnd.google-apps.folder"
_CAMPOS = "id,name,mimeType,size,webViewLink,parents"
# Los de Google no se bajan: se exportan (tipo, extensión).
EXPORTAR = {
    "application/vnd.google-apps.document": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"),
    "application/vnd.google-apps.spreadsheet": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"),
    "application/vnd.google-apps.presentation": (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation", ".pptx"),
    "application/vnd.google-apps.drawing": ("application/pdf", ".pdf"),
}  # fmt: skip
# Hasta este tamaño se sube de una; más grande, por partes (múltiplos de 256 KiB).
SUBIDA_SIMPLE = 5 * 1024 * 1024
PARTE = 256 * 1024 * 40  # 10 MiB


def _archivo() -> Path:
    return paths.data_dir() / "google_drive.json"


class GoogleDrive:
    nombre = "Google Drive"
    clave = "drive"

    def __init__(
        self,
        pedir: Callable[..., tuple[int, Any]] = oauth.pedir,
        archivo: Callable[[], Path] = _archivo,
        transferir: Callable[..., tuple[int, dict[str, str], bytes]] | None = None,
    ) -> None:
        self._pedir = pedir
        self._archivo = archivo
        # Para bajar y subir por partes: hace falta leer cabeceras y escribir
        # directo al disco, que `oauth.pedir` no hace.
        self._transferir = transferir or _transferir
        self._rutas: dict[str, tuple[str, str]] = {}  # id → (nombre, id del padre)
        self._raiz = ""

    # --- La cuenta ------------------------------------------------------------

    def conectada(self) -> bool:
        return oauth.leer(self._archivo()) is not None

    def estado(self) -> str:
        datos = oauth.leer(self._archivo())
        return f"Conectada: {datos.get('cuenta') or 'tu cuenta'}" if datos else "Sin conectar"

    def conectar(self, client_id: str, secreto: str, abrir: Callable[[str], Any]) -> str:
        """Bloquea (navegador): desde un hilo aparte."""
        if not secreto.strip():
            raise SinNube("Falta el secreto del cliente (Client Secret) de tu app de Google.")
        try:
            tokens = oauth.iniciar_sesion(SERVICIO, client_id, abrir, secreto.strip())
        except oauth.SinAcceso as error:
            raise SinNube(str(error)) from error
        if "refresh_token" not in tokens:
            raise SinNube("Google no dio acceso permanente: volvé a conectar.")
        datos = {
            "client_id": client_id.strip(),
            "secreto": secreto.strip(),
            **{k: tokens[k] for k in ("access_token", "refresh_token", "vence")},
        }
        oauth.guardar(self._archivo(), datos)
        yo = self._api("GET", "/about?fields=user(emailAddress,displayName)")
        usuario = (yo or {}).get("user") or {}
        cuenta = str(usuario.get("emailAddress") or usuario.get("displayName") or "tu cuenta")
        # Para avisar antes de que venza (proyecto «En prueba»: 7 días).
        oauth.guardar(self._archivo(), {**datos, "cuenta": cuenta, "conectada_el": time.time()})
        return cuenta

    def pendiente_de_aviso(self) -> float | None:
        """Cuándo se conectó, si todavía no se avisó del vencimiento semanal."""
        datos = oauth.leer(self._archivo())
        if not datos or "conectada_el" not in datos or datos.get("avisado"):
            return None
        return float(datos["conectada_el"])

    def marcar_avisado(self) -> None:
        datos = oauth.leer(self._archivo())
        if datos:
            oauth.guardar(self._archivo(), {**datos, "avisado": True})

    def reconectar(self, abrir: Callable[[str], Any]) -> str:
        """Con el Client ID y el secreto ya guardados: para el vencimiento
        semanal, sin volver a pegar nada."""
        datos = oauth.leer(self._archivo())
        if not datos or not datos.get("client_id") or not datos.get("secreto"):
            raise SinNube("No hay datos guardados de tu app de Google: conectala de nuevo.")
        return self.conectar(str(datos["client_id"]), str(datos["secreto"]), abrir)

    def desconectar(self) -> None:
        self._archivo().unlink(missing_ok=True)

    def _acceso(self, renovar: bool = False) -> str:
        datos = oauth.leer(self._archivo())
        if datos is None:
            raise SinNube("Google Drive no está conectado (Preferencias → Cuentas).")
        if not renovar and time.time() < float(datos.get("vence", 0)):
            return str(datos["access_token"])
        try:
            nuevos = oauth.renovar(
                SERVICIO,
                str(datos.get("client_id", "")),
                str(datos.get("refresh_token", "")),
                str(datos.get("secreto", "")),
            )
        except oauth.SinAcceso as error:
            raise SinNube(
                "Google Drive pidió volver a conectar la cuenta (Preferencias → Cuentas). "
                "Si pasa cada semana, el proyecto de Google Cloud quedó «en prueba»: pasalo a "
                "«en producción»."
            ) from error
        datos |= {k: nuevos[k] for k in ("access_token", "refresh_token", "vence") if k in nuevos}
        oauth.guardar(self._archivo(), datos)
        return str(datos["access_token"])

    def _api(self, metodo: str, ruta: str, esperado: tuple[int, ...] = (200,), **kw: Any) -> Any:
        url = ruta if ruta.startswith("http") else API + ruta
        try:
            codigo, datos = self._pedir(metodo, url, acceso=self._acceso(), **kw)
            if codigo == 401:
                codigo, datos = self._pedir(metodo, url, acceso=self._acceso(renovar=True), **kw)
        except oauth.SinConexion as error:
            raise SinNube(f"No pude conectarme con Google Drive ({error}).") from error
        if codigo not in esperado:
            raise SinNube(f"Google Drive respondió con un error: {_motivo(datos, codigo)}.")
        return datos

    def _buscar_archivos(self, consulta: str, tope: int = 25) -> list[dict[str, Any]]:
        parametros = {
            "q": f"({consulta}) and trashed = false",
            "fields": f"files({_CAMPOS})",
            "pageSize": str(tope),
            "spaces": "drive",
        }
        # Drive no deja ordenar si se busca en el contenido: ahí ordena él, por
        # relevancia (lo dijo con la cuenta de verdad, 27/09/2026).
        if "fullText" not in consulta:
            parametros["orderBy"] = "folder,name"
        datos = self._api("GET", f"/files?{urllib.parse.urlencode(parametros)}")
        return list((datos or {}).get("files", []))

    # --- Rutas ------------------------------------------------------------------

    def _id_raiz(self) -> str:
        if not self._raiz:
            self._raiz = str(self._api("GET", "/files/root?fields=id")["id"])
        return self._raiz

    def _carpeta_de(self, item: dict[str, Any]) -> str:
        """«Casa/Viejos»: subiendo por los padres (hasta 10). Si no llega a la
        raíz (lo compartido con el usuario), «Compartidos»."""
        partes: list[str] = []
        padre = (item.get("parents") or [""])[0]
        raiz = self._id_raiz()
        for _ in range(10):
            if not padre or padre == raiz:
                return "/".join(reversed(partes))
            if padre not in self._rutas:
                datos = self._api("GET", f"/files/{padre}?fields=id,name,parents")
                self._rutas[padre] = (str(datos.get("name", "")), (datos.get("parents") or [""])[0])
            nombre, padre = self._rutas[padre]
            partes.append(nombre)
        return "Compartidos"

    def _id_de_carpeta(self, carpeta: str) -> str:
        actual = self._id_raiz()
        for parte in [p for p in carpeta.strip("/").split("/") if p]:
            encontradas = self._buscar_archivos(
                f"'{actual}' in parents and name = '{_escapar(parte)}' and mimeType = '{CARPETA}'"
            )
            if not encontradas:
                raise SinNube(f"No encontré la carpeta «{carpeta}» en Google Drive.")
            actual = str(encontradas[0]["id"])
        return actual

    def _de_drive(self, item: dict[str, Any]) -> Archivo:
        return Archivo(
            id=str(item.get("id", "")),
            nombre=str(item.get("name", "")),
            carpeta=self._carpeta_de(item),
            es_carpeta=item.get("mimeType") == CARPETA,
            tamano=int(item.get("size") or 0),
            web=str(item.get("webViewLink") or ""),
        )

    # --- Los archivos ---------------------------------------------------------

    def buscar(self, texto: str) -> list[Archivo]:
        """Por nombre y por contenido (Drive busca dentro de los documentos)."""
        t = _escapar(texto)
        return [
            self._de_drive(i)
            for i in self._buscar_archivos(f"name contains '{t}' or fullText contains '{t}'")
        ]

    def listar(self, carpeta: str) -> list[Archivo]:
        id_ = self._id_de_carpeta(carpeta)
        return [self._de_drive(i) for i in self._buscar_archivos(f"'{id_}' in parents", 200)]

    def bajar(self, archivo: Archivo, destino: Path) -> Path:
        datos = self._api("GET", f"/files/{archivo.id}?fields=id,name,mimeType")
        tipo = str((datos or {}).get("mimeType", ""))
        nombre = archivo.nombre
        if tipo in EXPORTAR:
            exportado, extension = EXPORTAR[tipo]
            url = f"{API}/files/{archivo.id}/export?mimeType={urllib.parse.quote(exportado)}"
            nombre += extension
        elif tipo.startswith("application/vnd.google-apps."):
            raise SinNube(f"«{archivo.nombre}» es un tipo de Google que no se puede bajar.")
        else:
            url = f"{API}/files/{archivo.id}?alt=media"
        destino.mkdir(parents=True, exist_ok=True)
        final = _libre(destino / nombre)
        codigo, _cab, cuerpo = self._transferir("GET", url, self._acceso(), destino=final)
        if codigo != 200:
            final.unlink(missing_ok=True)
            raise SinNube(
                f"Google Drive no dejó bajar «{archivo.nombre}» ({_motivo_bytes(cuerpo, codigo)})."
            )
        return final

    def subir(self, origen: Path, carpeta: str) -> Archivo:
        """Drive admite dos con el mismo nombre: nunca pisa."""
        metadatos = {"name": origen.name, "parents": [self._id_de_carpeta(carpeta)]}
        if origen.stat().st_size <= SUBIDA_SIMPLE:
            limite = "cecelimite"
            cuerpo = (
                (
                    f"--{limite}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
                    f"{json.dumps(metadatos)}\r\n--{limite}\r\n"
                    "Content-Type: application/octet-stream\r\n\r\n"
                ).encode()
                + origen.read_bytes()
                + f"\r\n--{limite}--".encode()
            )
            item = self._api(
                "POST", f"{SUBIDAS}?uploadType=multipart&fields={_CAMPOS}", datos=cuerpo,
                cabeceras={"Content-Type": f"multipart/related; boundary={limite}"},
            )  # fmt: skip
            return self._de_drive(item)
        codigo, cabeceras, cuerpo = self._transferir(
            "POST", f"{SUBIDAS}?uploadType=resumable&fields={_CAMPOS}", self._acceso(),
            datos=json.dumps(metadatos).encode(),
            cabeceras={"Content-Type": "application/json; charset=UTF-8"},
        )  # fmt: skip
        sesion = cabeceras.get("location") or cabeceras.get("Location")
        if codigo != 200 or not sesion:
            raise SinNube(f"Google Drive no abrió la subida ({_motivo_bytes(cuerpo, codigo)}).")
        return self._subir_por_partes(sesion, origen)

    def _subir_por_partes(self, url: str, origen: Path) -> Archivo:
        total = origen.stat().st_size
        with origen.open("rb") as abierto:
            desde = 0
            while desde < total:
                parte = abierto.read(PARTE)
                hasta = desde + len(parte) - 1
                codigo, _cab, cuerpo = self._transferir(
                    "PUT", url, self._acceso(), datos=parte,
                    cabeceras={"Content-Range": f"bytes {desde}-{hasta}/{total}"},
                )  # fmt: skip
                # 308: «seguí mandando»; 200/201: terminó.
                if codigo not in (200, 201, 308):
                    raise SinNube(
                        f"Google Drive cortó la subida ({_motivo_bytes(cuerpo, codigo)})."
                    )
                desde = hasta + 1
        return self._de_drive(json.loads(cuerpo))

    def enlace(self, archivo: Archivo) -> str:
        """De sólo lectura, para cualquiera que tenga el enlace."""
        self._api(
            "POST", f"/files/{archivo.id}/permissions?fields=id",
            json_={"role": "reader", "type": "anyone"},
        )  # fmt: skip
        datos = self._api("GET", f"/files/{archivo.id}?fields=webViewLink")
        return str((datos or {}).get("webViewLink", ""))

    def existe_carpeta(self, carpeta: str) -> bool:
        try:
            self._id_de_carpeta(carpeta)
        except SinNube as error:
            if "No encontré la carpeta" in str(error):
                return False
            raise
        return True

    def crear_carpeta(self, carpeta: str) -> None:
        """Una carpeta en la raíz (la de Cece). Si ya estaba, no pasa nada."""
        if self.existe_carpeta(carpeta):
            return
        self._api(
            "POST", "/files?fields=id",
            json_={"name": carpeta, "mimeType": CARPETA, "parents": [self._id_raiz()]},
        )  # fmt: skip

    def borrar(self, archivo: Archivo) -> None:
        """A la papelera de Drive: `DELETE` lo borraría del todo, sin vuelta."""
        self._api("PATCH", f"/files/{archivo.id}?fields=id", json_={"trashed": True})

    def renombrar(self, archivo: Archivo, nombre: str, carpeta: str | None) -> Archivo:
        """Drive admite dos con el mismo nombre; Cece no: si ya hay uno, avisa."""
        datos = self._api("GET", f"/files/{archivo.id}?fields=id,parents")
        padre_actual = (datos.get("parents") or [""])[0]
        destino = self._id_de_carpeta(carpeta) if carpeta is not None else padre_actual
        repetidos = self._buscar_archivos(f"'{destino}' in parents and name = '{_escapar(nombre)}'")
        if any(r.get("id") != archivo.id for r in repetidos):
            raise SinNube(f"Ya hay un «{nombre}» en esa carpeta de Google Drive: no lo piso.")
        consulta = f"fields={_CAMPOS}"
        if destino != padre_actual:
            consulta += f"&addParents={destino}&removeParents={padre_actual}"
        item = self._api("PATCH", f"/files/{archivo.id}?{consulta}", json_={"name": nombre})
        return self._de_drive(item)


def _escapar(texto: str) -> str:
    """Para las consultas de Drive: la barra y la comilla simple, con barra."""
    return texto.replace("\\", "\\\\").replace("'", "\\'")


def _motivo(datos: Any, codigo: int) -> str:
    if isinstance(datos, dict):
        error = datos.get("error")
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])
    return f"código {codigo}"


def _motivo_bytes(cuerpo: bytes, codigo: int) -> str:
    try:
        return _motivo(json.loads(cuerpo), codigo)
    except ValueError:
        return f"código {codigo}"


def _libre(ruta: Path) -> Path:
    if not ruta.exists():
        return ruta
    for numero in range(1, 1000):
        otra = ruta.with_name(f"{ruta.stem} ({numero}){ruta.suffix}")
        if not otra.exists():
            return otra
    raise SinNube(f"Ya hay demasiados «{ruta.name}» en {ruta.parent}.")


def _transferir(
    metodo: str,
    url: str,
    acceso: str,
    datos: bytes | None = None,
    cabeceras: dict[str, str] | None = None,
    destino: Path | None = None,
) -> tuple[int, dict[str, str], bytes]:
    """(código, cabeceras, cuerpo). Con `destino`, el cuerpo va directo al
    disco (sin pisar: «x»), no a la memoria."""
    pedido = urllib.request.Request(
        url, data=datos, method=metodo,
        headers={"Authorization": f"Bearer {acceso}", **(cabeceras or {})},
    )  # fmt: skip
    try:
        respuesta = urllib.request.urlopen(pedido, timeout=120)  # noqa: S310
    except urllib.error.HTTPError as error:
        if error.code == 308:  # subida por partes: «seguí»
            return 308, dict(error.headers.items()), b""
        return error.code, dict(error.headers.items()), error.read()
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise SinNube(f"No pude conectarme con Google Drive ({error}).") from error
    with respuesta:
        cabecera = dict(respuesta.headers.items())
        if destino is None:
            return respuesta.status, cabecera, respuesta.read()
        try:
            salida = destino.open("xb")
        except FileExistsError as error:  # no es nuestro: no se toca
            raise SinNube(f"Ya existe {destino}.") from error
        try:
            with salida:
                shutil.copyfileobj(respuesta, salida)
        except OSError as error:
            destino.unlink(missing_ok=True)
            raise SinNube(f"No pude guardar el archivo ({error}).") from error
        return respuesta.status, cabecera, b""
