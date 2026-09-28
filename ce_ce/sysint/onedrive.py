"""OneDrive por Microsoft Graph, con el acceso de GNOME o de una app propia (26/09/2026).

Dos fuentes de acceso para la misma API, a elección del usuario:

- **GNOME** (Configuración → Cuentas en línea → Microsoft 365, con «Archivos»
  prendido): GNOME trae su app registrada y guarda el acceso en su llavero.
  Cece le pide uno momentáneo por D-Bus (`OAuth2Based.GetAccessToken`); sus
  permisos incluyen `files.readwrite.all` (visto en libgoa 3.58).
- **App propia**, como Google Drive: el usuario registra una app en
  entra.microsoft.com (cliente público, sin secreto) y pega el Client ID en
  Preferencias → Cuentas. El acceso queda en `onedrive.json` (0600).

Si están las dos, manda la propia: es la que el usuario conectó desde Cece.
"""

from __future__ import annotations

import logging
import shutil
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ce_ce.core import paths
from ce_ce.core.herramientas.nube import Archivo, SinNube
from ce_ce.sysint import oauth

log = logging.getLogger(__name__)

GRAPH = "https://graph.microsoft.com/v1.0"
SERVICIO = oauth.Servicio(
    nombre="OneDrive",
    autorizar="https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
    token="https://login.microsoftonline.com/common/oauth2/v2.0/token",
    permisos="offline_access Files.ReadWrite.All User.Read",
    # Microsoft registra «http://localhost» para las apps de escritorio.
    anfitrion="localhost",
)
_CAMPOS = "id,name,folder,file,size,webUrl,parentReference"
# Hasta este tamaño se sube de una; más grande, por partes (lo pide Graph).
SUBIDA_SIMPLE = 4 * 1024 * 1024
# Cada parte, múltiplo de 320 KiB (lo pide Graph): 10 MiB.
PARTE = 320 * 1024 * 32


def _archivo() -> Path:
    return paths.data_dir() / "onedrive.json"


# --- GNOME (Cuentas en línea) -------------------------------------------------------


@dataclass(frozen=True)
class CuentaDeGnome:
    ruta: str  # el objeto de la cuenta en D-Bus
    nombre: str  # el mail, como lo muestra GNOME
    archivos: bool  # si el usuario dejó prendido «Archivos»
    atencion: bool  # GNOME pide volver a iniciar sesión


def cuenta_de_gnome() -> CuentaDeGnome | None:
    """La cuenta de Microsoft 365 de Cuentas en línea, si hay."""
    try:
        from gi.repository import Gio

        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        objetos = bus.call_sync(
            "org.gnome.OnlineAccounts", "/org/gnome/OnlineAccounts",
            "org.freedesktop.DBus.ObjectManager", "GetManagedObjects",
            None, None, Gio.DBusCallFlags.NONE, 5000, None,
        ).unpack()[0]  # fmt: skip
    except Exception as error:  # sin GNOME, sin D-Bus: no hay
        log.info("Sin Cuentas en línea: %s", error)
        return None
    for ruta, interfaces in objetos.items():
        cuenta = interfaces.get("org.gnome.OnlineAccounts.Account") or {}
        if cuenta.get("ProviderType") == "ms_graph" and (
            "org.gnome.OnlineAccounts.OAuth2Based" in interfaces
        ):
            return CuentaDeGnome(
                ruta=str(ruta),
                nombre=str(cuenta.get("PresentationIdentity") or cuenta.get("Identity") or ""),
                archivos=not cuenta.get("FilesDisabled", False),
                atencion=bool(cuenta.get("AttentionNeeded", False)),
            )
    return None


def acceso_de_gnome(cuenta: CuentaDeGnome) -> str:
    from gi.repository import Gio

    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        respuesta = bus.call_sync(
            "org.gnome.OnlineAccounts", cuenta.ruta,
            "org.gnome.OnlineAccounts.OAuth2Based", "GetAccessToken",
            None, None, Gio.DBusCallFlags.NONE, 20000, None,
        ).unpack()  # fmt: skip
    except Exception as error:
        raise SinNube(
            "GNOME no dio acceso a OneDrive: volvé a iniciar sesión en Configuración → "
            "Cuentas en línea."
        ) from error
    return str(respuesta[0])


def abrir_cuentas_en_linea() -> None:
    import subprocess

    subprocess.Popen(["gnome-control-center", "online-accounts"])  # noqa: S607


# --- El cliente -----------------------------------------------------------------------


class OneDrive:
    nombre = "OneDrive"
    clave = "onedrive"

    def __init__(
        self,
        pedir: Callable[..., tuple[int, Any]] = oauth.pedir,
        gnome: Callable[[], CuentaDeGnome | None] = cuenta_de_gnome,
        acceso_gnome: Callable[[CuentaDeGnome], str] = acceso_de_gnome,
        archivo: Callable[[], Path] = _archivo,
        bajar_url: Callable[[str, Path], None] | None = None,
    ) -> None:
        self._pedir = pedir
        self._gnome = gnome
        self._acceso_gnome = acceso_gnome
        self._archivo = archivo
        self._bajar_url = bajar_url or _bajar_url

    # --- La cuenta ------------------------------------------------------------

    def fuente(self) -> str:
        """«propia», «gnome» o vacío: de dónde sale el acceso ahora."""
        if oauth.leer(self._archivo()) is not None:
            return "propia"
        cuenta = self._gnome()
        return "gnome" if cuenta is not None and cuenta.archivos else ""

    def conectada(self) -> bool:
        return bool(self.fuente())

    def estado(self) -> str:
        """Una frase para Preferencias."""
        propia = oauth.leer(self._archivo())
        if propia is not None:
            return f"Conectada con tu app: {propia.get('cuenta') or 'tu cuenta'}"
        cuenta = self._gnome()
        if cuenta is None:
            return "Sin conectar"
        if not cuenta.archivos:
            return f"{cuenta.nombre}: en Cuentas en línea, prendé «Archivos»"
        if cuenta.atencion:
            return f"{cuenta.nombre}: GNOME pide volver a iniciar sesión"
        return f"Conectada por GNOME: {cuenta.nombre}"

    def conectar(self, client_id: str, abrir: Callable[[str], Any]) -> str:
        """Con la app propia. Bloquea (navegador): desde un hilo aparte."""
        try:
            tokens = oauth.iniciar_sesion(SERVICIO, client_id, abrir)
        except oauth.SinAcceso as error:
            raise SinNube(str(error)) from error
        datos = {"client_id": client_id.strip(), **_lo_que_se_guarda(tokens)}
        oauth.guardar(self._archivo(), datos)
        yo = self._graph("GET", "/me")
        cuenta = str(yo.get("userPrincipalName") or yo.get("displayName") or "tu cuenta")
        oauth.guardar(self._archivo(), {**datos, "cuenta": cuenta})
        return cuenta

    def desconectar(self) -> None:
        """Sólo la app propia: la de GNOME se quita en Cuentas en línea."""
        self._archivo().unlink(missing_ok=True)

    def _acceso(self, renovar: bool = False) -> str:
        propia = oauth.leer(self._archivo())
        if propia is not None:
            if not renovar and time.time() < float(propia.get("vence", 0)):
                return str(propia["access_token"])
            try:
                nuevos = oauth.renovar(
                    SERVICIO, str(propia.get("client_id", "")), str(propia.get("refresh_token"))
                )
            except oauth.SinAcceso as error:
                raise SinNube(
                    "OneDrive pidió volver a conectar la cuenta (Preferencias → Cuentas)."
                ) from error
            propia |= _lo_que_se_guarda(nuevos)
            oauth.guardar(self._archivo(), propia)
            return str(propia["access_token"])
        cuenta = self._gnome()
        if cuenta is None or not cuenta.archivos:
            raise SinNube("OneDrive no está conectado (Preferencias → Cuentas).")
        return self._acceso_gnome(cuenta)

    def _graph(
        self, metodo: str, ruta: str, esperado: tuple[int, ...] = (200, 201), **kw: Any
    ) -> Any:
        url = ruta if ruta.startswith("http") else GRAPH + ruta
        try:
            codigo, datos = self._pedir(metodo, url, acceso=self._acceso(), **kw)
            if codigo == 401:  # vencido antes de tiempo: se renueva una vez
                codigo, datos = self._pedir(metodo, url, acceso=self._acceso(renovar=True), **kw)
        except oauth.SinConexion as error:
            raise SinNube(f"No pude conectarme con OneDrive ({error}).") from error
        if codigo not in esperado:
            raise SinNube(f"OneDrive respondió con un error: {_motivo(datos, codigo)}.")
        return datos

    # --- Los archivos ---------------------------------------------------------

    def buscar(self, texto: str) -> list[Archivo]:
        consulta = texto.replace("'", "''")
        ruta = (
            f"/me/drive/root/search(q='{urllib.parse.quote(consulta)}')?$top=25&$select={_CAMPOS}"
        )
        return [_de_graph(i) for i in (self._graph("GET", ruta) or {}).get("value", [])]

    def listar(self, carpeta: str) -> list[Archivo]:
        base = f"/me/drive/root:/{_ruta(carpeta)}:" if carpeta else "/me/drive/root"
        datos = self._graph("GET", f"{base}/children?$top=200&$select={_CAMPOS}")
        return [_de_graph(i) for i in (datos or {}).get("value", [])]

    def bajar(self, archivo: Archivo, destino: Path) -> Path:
        """A `destino` (una carpeta), sin pisar: «contrato (1).pdf» si ya está."""
        # Sin «$select»: en las cuentas personales, pedir la dirección de
        # descarga por su nombre la deja afuera (probado el 26/09/2026).
        datos = self._graph("GET", f"/me/drive/items/{archivo.id}")
        url = (datos or {}).get("@microsoft.graph.downloadUrl")
        if not url:
            raise SinNube(f"OneDrive no dio cómo bajar «{archivo.nombre}».")
        destino.mkdir(parents=True, exist_ok=True)
        final = _libre(destino / archivo.nombre)
        self._bajar_url(str(url), final)
        return final

    def subir(self, origen: Path, carpeta: str) -> Archivo:
        """Si ya hay uno con ese nombre, OneDrive le cambia el nombre al nuevo."""
        destino = _ruta(f"{carpeta}/{origen.name}" if carpeta else origen.name)
        if origen.stat().st_size <= SUBIDA_SIMPLE:
            item = self._graph(
                "PUT",
                f"/me/drive/root:/{destino}:/content?@microsoft.graph.conflictBehavior=rename",
                datos=origen.read_bytes(),
                cabeceras={"Content-Type": "application/octet-stream"},
            )
            return _de_graph(item)
        sesion = self._graph(
            "POST",
            f"/me/drive/root:/{destino}:/createUploadSession",
            json_={"item": {"@microsoft.graph.conflictBehavior": "rename"}},
        )
        return self._subir_por_partes(str(sesion["uploadUrl"]), origen)

    def _subir_por_partes(self, url: str, origen: Path) -> Archivo:
        total = origen.stat().st_size
        with origen.open("rb") as abierto:
            desde = 0
            while desde < total:
                parte = abierto.read(PARTE)
                hasta = desde + len(parte) - 1
                # La dirección de la sesión ya autoriza: sin «Authorization».
                codigo, datos = self._pedir(
                    "PUT", url, datos=parte,
                    cabeceras={"Content-Range": f"bytes {desde}-{hasta}/{total}"},
                    espera=120,
                )  # fmt: skip
                if codigo not in (200, 201, 202):
                    raise SinNube(f"OneDrive cortó la subida: {_motivo(datos, codigo)}.")
                desde = hasta + 1
        return _de_graph(datos)

    def enlace(self, archivo: Archivo) -> str:
        """De sólo lectura. Si la organización no deja «cualquiera con el
        enlace», uno para la organización."""
        for alcance in ("anonymous", "organization"):
            try:
                datos = self._graph(
                    "POST",
                    f"/me/drive/items/{archivo.id}/createLink",
                    json_={"type": "view", "scope": alcance},
                )
            except SinNube:
                if alcance == "organization":
                    raise
                continue
            return str(((datos or {}).get("link") or {}).get("webUrl", ""))
        return ""

    def renombrar(self, archivo: Archivo, nombre: str, carpeta: str | None) -> Archivo:
        """Nombre nuevo y, si `carpeta` no es None, otra carpeta ("" es la raíz).
        Si ya hay uno con ese nombre, OneDrive dice que no: nunca se pisa."""
        cambios: dict[str, Any] = {"name": nombre}
        if carpeta is not None:
            ruta = f"/me/drive/root:/{_ruta(carpeta)}" if carpeta else "/me/drive/root"
            destino = self._graph("GET", f"{ruta}?$select=id,folder")
            if "folder" not in (destino or {}):
                raise SinNube(f"«{carpeta}» no es una carpeta de OneDrive.")
            cambios["parentReference"] = {"id": destino["id"]}
        try:
            item = self._graph(
                "PATCH", f"/me/drive/items/{archivo.id}?$select={_CAMPOS}", json_=cambios
            )
        except SinNube as error:
            if "exist" in str(error).lower():  # 409: «Name already exists»
                raise SinNube(
                    f"Ya hay un «{nombre}» en esa carpeta de OneDrive: no lo piso."
                ) from error
            raise
        return _de_graph(item)

    def existe_carpeta(self, carpeta: str) -> bool:
        url = f"/me/drive/root:/{_ruta(carpeta)}?$select=id,folder"
        try:
            codigo, datos = self._pedir("GET", GRAPH + url, acceso=self._acceso())
        except oauth.SinConexion as error:
            raise SinNube(f"No pude conectarme con OneDrive ({error}).") from error
        return codigo == 200 and "folder" in (datos or {})

    def crear_carpeta(self, carpeta: str) -> None:
        """Una carpeta en la raíz (la de Cece). Si ya estaba, no pasa nada."""
        self._graph(
            "POST", "/me/drive/root/children", esperado=(200, 201, 409),
            json_={"name": carpeta, "folder": {}, "@microsoft.graph.conflictBehavior": "fail"},
        )  # fmt: skip

    def borrar(self, archivo: Archivo) -> None:
        """A la papelera de OneDrive (Graph no borra del todo con DELETE)."""
        self._graph("DELETE", f"/me/drive/items/{archivo.id}", esperado=(204,))


def _lo_que_se_guarda(tokens: dict[str, Any]) -> dict[str, Any]:
    return {k: tokens[k] for k in ("access_token", "refresh_token", "vence") if k in tokens}


def _de_graph(item: dict[str, Any]) -> Archivo:
    padre = str((item.get("parentReference") or {}).get("path") or "")
    # «/drive/root:/Facultad/2026» → «Facultad/2026»
    carpeta = (
        urllib.parse.unquote(padre.split("root:", 1)[1].strip("/")) if "root:" in padre else ""
    )
    return Archivo(
        id=str(item.get("id", "")),
        nombre=str(item.get("name", "")),
        carpeta=carpeta,
        es_carpeta="folder" in item,
        tamano=int(item.get("size") or 0),
        web=str(item.get("webUrl") or ""),
    )


def _ruta(ruta: str) -> str:
    return urllib.parse.quote(ruta.strip("/"), safe="/")


def _motivo(datos: Any, codigo: int) -> str:
    if isinstance(datos, dict):
        error = datos.get("error")
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])
    return f"código {codigo}"


def _libre(ruta: Path) -> Path:
    if not ruta.exists():
        return ruta
    for numero in range(1, 1000):
        otra = ruta.with_name(f"{ruta.stem} ({numero}){ruta.suffix}")
        if not otra.exists():
            return otra
    raise SinNube(f"Ya hay demasiados «{ruta.name}» en {ruta.parent}.")


def _bajar_url(url: str, destino: Path) -> None:
    """Directo al disco, sin tenerlo entero en memoria. La dirección ya autoriza."""
    try:
        salida = destino.open("xb")  # «x»: nunca pisa uno que ya esté
    except FileExistsError as error:
        raise SinNube(f"Ya existe {destino}.") from error
    try:
        with salida, urllib.request.urlopen(url, timeout=60) as respuesta:  # noqa: S310
            shutil.copyfileobj(respuesta, salida)
    except OSError as error:
        destino.unlink(missing_ok=True)  # el que se empezó a escribir acá
        raise SinNube(f"No pude bajar el archivo ({error}).") from error
