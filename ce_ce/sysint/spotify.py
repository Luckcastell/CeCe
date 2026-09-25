"""Spotify: encontrar una playlist, canción, artista o álbum por su nombre y
darle play en la aplicación de la computadora (24/09/2026).

Dos partes, que funcionan con cuentas gratuitas y Premium:

- **Encontrar** necesita la API web de Spotify, con la cuenta del usuario: una
  «app» propia (creada por él en developer.spotify.com; sólo hace falta su
  Client ID) y un inicio de sesión, una vez, en el navegador. Es el flujo PKCE:
  no hay contraseña ni secreto guardado, sólo los permisos de leer sus
  playlists y su biblioteca.
- **Reproducir** es la orden `OpenUri` de MPRIS a la aplicación abierta. Se
  probó con la del usuario: dada una playlist, empieza a sonar.

Sin cuenta conectada, Cece abre la búsqueda y el usuario elige.
"""

from __future__ import annotations

import base64
import hashlib
import http.server
import json
import logging
import os
import secrets
import time
import unicodedata
import urllib.error
import urllib.parse
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from ce_ce.core import paths
from ce_ce.sysint import web

log = logging.getLogger(__name__)

PUERTO = 43019
REDIRECCION = f"http://127.0.0.1:{PUERTO}/callback"
PERMISOS = "playlist-read-private playlist-read-collaborative user-library-read"
_API = "https://api.spotify.com/v1"
_CUENTAS = "https://accounts.spotify.com"
# Cuánto se espera el inicio de sesión en el navegador.
ESPERA_DEL_INICIO_S = 180


class SinSpotify(Exception):
    """No hay cuenta conectada, o no se pudo hablar con Spotify. Mensaje claro."""


@dataclass(frozen=True)
class Encontrado:
    uri: str
    nombre: str
    tipo: str  # playlist, album, artist, track
    de: str = ""  # el dueño de la playlist o el artista

    def decir(self) -> str:
        tipos = {"playlist": "la playlist", "album": "el álbum", "artist": "el artista",
                 "track": "la canción"}  # fmt: skip
        extra = f" de {self.de}" if self.de else ""
        return f"{tipos.get(self.tipo, self.tipo)} «{self.nombre}»{extra}"


def _archivo() -> Path:
    return paths.data_dir() / "spotify.json"


def _plano(texto: str) -> str:
    descompuesto = unicodedata.normalize("NFKD", texto.casefold())
    return " ".join("".join(c for c in descompuesto if not unicodedata.combining(c)).split())


# --- La cuenta ------------------------------------------------------------------------


def conectada() -> bool:
    return _archivo().is_file()


def desconectar() -> None:
    _archivo().unlink(missing_ok=True)


def _guardar(datos: dict[str, Any]) -> None:
    destino = _archivo()
    destino.parent.mkdir(parents=True, exist_ok=True)
    # Sólo el usuario puede leerlo: tiene el permiso de entrar a su cuenta.
    descriptor = os.open(destino, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
        json.dump(datos, archivo)


def _pedir_token(formulario: dict[str, str]) -> dict[str, Any]:
    try:
        texto, _tipo = web.bajar(f"{_CUENTAS}/api/token", formulario=formulario)
    except web.SinConexion as error:
        raise SinSpotify(f"Spotify no dio acceso. {error}") from error
    try:
        return dict(json.loads(texto))
    except ValueError as error:
        raise SinSpotify("Spotify respondió algo que no se entiende.") from error


def iniciar_sesion(client_id: str, abrir: Any) -> str:
    """Abre el navegador para autorizar, espera la vuelta y guarda los tokens.

    Devuelve el nombre de la cuenta. Bloquea hasta ESPERA_DEL_INICIO_S: llamarla
    desde un hilo aparte.
    """
    client_id = client_id.strip()
    if not client_id:
        raise SinSpotify("Falta el Client ID de la app de Spotify.")
    verificador = secrets.token_urlsafe(64)[:96]
    desafio = (
        base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    estado = secrets.token_urlsafe(16)
    recibido: dict[str, str] = {}

    class Vuelta(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 (nombre de http.server)
            consulta = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if consulta.get("state", [""])[0] == estado:
                recibido.update({k: v[0] for k, v in consulta.items()})
            bien = "code" in recibido
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            mensaje = (
                "Listo: Cece ya puede usar tu Spotify. Podés cerrar esta pestaña."
                if bien
                else "No se autorizó. Podés cerrar esta pestaña y volver a intentarlo."
            )
            self.wfile.write(f"<html><body><h2>{mensaje}</h2></body></html>".encode())

        def log_message(self, *_argumentos: Any) -> None:
            pass

    servidor = http.server.HTTPServer(("127.0.0.1", PUERTO), Vuelta)
    servidor.timeout = 1
    abrir(
        f"{_CUENTAS}/authorize?"
        + urllib.parse.urlencode(
            {
                "client_id": client_id,
                "response_type": "code",
                "redirect_uri": REDIRECCION,
                "code_challenge_method": "S256",
                "code_challenge": desafio,
                "scope": PERMISOS,
                "state": estado,
            }
        )
    )
    limite = time.monotonic() + ESPERA_DEL_INICIO_S
    try:
        while not recibido and time.monotonic() < limite:
            servidor.handle_request()
    finally:
        servidor.server_close()
    if "code" not in recibido:
        raise SinSpotify(
            "No se completó el inicio de sesión en Spotify"
            + (f" ({recibido['error']})." if "error" in recibido else " a tiempo.")
        )
    tokens = _pedir_token(
        {
            "grant_type": "authorization_code",
            "code": recibido["code"],
            "redirect_uri": REDIRECCION,
            "client_id": client_id,
            "code_verifier": verificador,
        }
    )
    if "access_token" not in tokens:
        raise SinSpotify(f"Spotify no dio acceso: {tokens.get('error_description', tokens)}")
    _guardar(
        {
            "client_id": client_id,
            "access_token": tokens["access_token"],
            "refresh_token": tokens.get("refresh_token", ""),
            "vence": time.time() + int(tokens.get("expires_in", 3600)) - 60,
        }
    )
    yo = _api("/me")
    return str(yo.get("display_name") or yo.get("id") or "tu cuenta")


def _token() -> str:
    try:
        datos = json.loads(_archivo().read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SinSpotify("Spotify no está conectado (Preferencias → General → Spotify).") from error
    if time.time() < float(datos.get("vence", 0)):
        return str(datos["access_token"])
    nuevos = _pedir_token(
        {
            "grant_type": "refresh_token",
            "refresh_token": datos.get("refresh_token", ""),
            "client_id": datos.get("client_id", ""),
        }
    )
    if "access_token" not in nuevos:
        raise SinSpotify("Spotify pidió volver a iniciar sesión (Preferencias → Spotify).")
    datos |= {
        "access_token": nuevos["access_token"],
        "refresh_token": nuevos.get("refresh_token", datos.get("refresh_token", "")),
        "vence": time.time() + int(nuevos.get("expires_in", 3600)) - 60,
    }
    _guardar(datos)
    return str(datos["access_token"])


def _api(ruta: str, parametros: dict[str, str] | None = None) -> Any:
    import urllib.request

    url = f"{_API}{ruta}" + (f"?{urllib.parse.urlencode(parametros)}" if parametros else "")
    pedido = urllib.request.Request(url, headers={"Authorization": f"Bearer {_token()}"})
    try:
        with urllib.request.urlopen(pedido, timeout=web.ESPERA_S) as respuesta:  # noqa: S310
            return json.load(respuesta)
    except urllib.error.HTTPError as error:
        raise SinSpotify(f"Spotify respondió con un error ({error.code}).") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise SinSpotify(f"No pude conectarme con Spotify ({error}).") from error


# --- Encontrar ----------------------------------------------------------------------


_TIPOS = {"playlist": "playlist", "cancion": "track", "tema": "track", "album": "album",
          "disco": "album", "artista": "artist"}  # fmt: skip


def buscar(que: str, tipo: str = "") -> Encontrado | None:
    """Primero las playlists del usuario (las suyas y las que sigue); después,
    todo Spotify. `tipo`: playlist, cancion, album o artista (vacío: cualquiera)."""
    buscado = _plano(que)
    tipo_api = _TIPOS.get(_plano(tipo), "")
    if tipo_api in ("", "playlist"):
        propia = _en_mis_playlists(buscado)
        if propia is not None:
            return propia
    tipos = tipo_api or "playlist,artist,album,track"
    resultados = _api("/search", {"q": que, "type": tipos, "limit": "5", "market": "from_token"})
    candidatos: list[tuple[float, Encontrado]] = []
    for clave, lista in resultados.items():
        for item in (lista or {}).get("items") or []:
            if not item:
                continue
            tipo_item = clave.rstrip("s")
            de = ""
            if tipo_item == "playlist":
                de = (item.get("owner") or {}).get("display_name", "")
            elif tipo_item in ("track", "album"):
                de = ", ".join(a.get("name", "") for a in item.get("artists", []))
            parecido = SequenceMatcher(None, buscado, _plano(item.get("name", ""))).ratio()
            candidatos.append((parecido, Encontrado(item["uri"], item["name"], tipo_item, de)))
    if not candidatos:
        return None
    return max(candidatos, key=lambda c: c[0])[1]


def _en_mis_playlists(buscado: str) -> Encontrado | None:
    mejor: tuple[float, Encontrado] | None = None
    desplazamiento = 0
    while desplazamiento < 500:
        pagina = _api("/me/playlists", {"limit": "50", "offset": str(desplazamiento)})
        for item in pagina.get("items") or []:
            if not item:
                continue
            nombre = _plano(item.get("name", ""))
            parecido = 1.0 if nombre == buscado else SequenceMatcher(None, buscado, nombre).ratio()
            if parecido >= 0.85 and (mejor is None or parecido > mejor[0]):
                dueno = (item.get("owner") or {}).get("display_name", "")
                mejor = (parecido, Encontrado(item["uri"], item["name"], "playlist", dueno))
        if not pagina.get("next"):
            break
        desplazamiento += 50
    return mejor[1] if mejor else None


# --- Reproducir ---------------------------------------------------------------------


def reproducir(uri: str, abrir: Any) -> None:
    """Le da play en la aplicación. Si no está abierta, la abre y espera."""
    from gi.repository import Gio, GLib

    from ce_ce.sysint import musica

    nombre = next((n for n in musica.reproductores() if ".spotify" in n), None)
    if nombre is None:
        abrir(uri)  # abre Spotify en esa playlist; después se le da play
        limite = time.monotonic() + 20
        while nombre is None and time.monotonic() < limite:
            time.sleep(0.5)
            nombre = next((n for n in musica.reproductores() if ".spotify" in n), None)
        if nombre is None:
            raise SinSpotify("Abrí Spotify, pero tardó demasiado en arrancar.")
        time.sleep(2)
    musica._bus().call_sync(  # noqa: SLF001
        nombre, "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player", "OpenUri",
        GLib.Variant("(s)", (uri,)), None, Gio.DBusCallFlags.NONE, 5000, None,
    )  # fmt: skip
