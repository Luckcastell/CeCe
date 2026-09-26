"""Iniciar sesión con OAuth 2 en el navegador, para una app de escritorio (26/09/2026).

El mismo camino que Spotify (`sysint/spotify.py`), para cualquier servicio:
OneDrive con app propia y Google Drive. Es el flujo con PKCE: Cece abre el
navegador, el usuario autoriza, el servicio vuelve a un servidor chiquito en
127.0.0.1 con un código, y ese código se cambia por el acceso. Sin
contraseñas; el acceso se guarda en un archivo que sólo lee el usuario.

Microsoft (cliente público) no pide secreto. Google sí, aunque aclara que en
una app de escritorio no protege nada: se guarda con el acceso, no en
`config.toml`.
"""

from __future__ import annotations

import base64
import hashlib
import http.server
import json
import os
import secrets
import time
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Cuánto se espera que el usuario autorice en el navegador.
ESPERA_DEL_INICIO_S = 180


class SinAcceso(Exception):
    """No se pudo iniciar sesión o renovar el acceso. Mensaje para el usuario."""


@dataclass(frozen=True)
class Servicio:
    nombre: str  # para los mensajes: «OneDrive», «Google Drive»
    autorizar: str
    token: str
    permisos: str
    # Microsoft registra «http://localhost»; Google, «http://127.0.0.1».
    anfitrion: str = "127.0.0.1"
    # Lo que cada servicio pide de más al autorizar.
    extra: tuple[tuple[str, str], ...] = ()


def iniciar_sesion(
    servicio: Servicio,
    client_id: str,
    abrir: Callable[[str], Any],
    secreto: str = "",
) -> dict[str, Any]:
    """Abre el navegador, espera la vuelta y devuelve el acceso (con `vence`).

    Bloquea hasta ESPERA_DEL_INICIO_S: llamarla desde un hilo aparte.
    """
    client_id = client_id.strip()
    if not client_id:
        raise SinAcceso(f"Falta el Client ID de tu app de {servicio.nombre}.")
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
                f"Listo: Cece ya puede usar tu {servicio.nombre}. Podés cerrar esta pestaña."
                if bien
                else "No se autorizó. Podés cerrar esta pestaña y volver a intentarlo."
            )
            self.wfile.write(f"<html><body><h2>{mensaje}</h2></body></html>".encode())

        def log_message(self, *_argumentos: Any) -> None:
            pass

    # Un puerto libre cualquiera: los dos servicios aceptan cualquiera en una
    # dirección de vuelta de esta máquina.
    servidor = http.server.HTTPServer(("127.0.0.1", 0), Vuelta)
    servidor.timeout = 1
    vuelta = f"http://{servicio.anfitrion}:{servidor.server_address[1]}"
    abrir(
        servicio.autorizar
        + "?"
        + urllib.parse.urlencode(
            {
                "client_id": client_id,
                "response_type": "code",
                "redirect_uri": vuelta,
                "code_challenge_method": "S256",
                "code_challenge": desafio,
                "scope": servicio.permisos,
                "state": estado,
                **dict(servicio.extra),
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
        motivo = recibido.get("error_description") or recibido.get("error")
        raise SinAcceso(
            f"No se completó el inicio de sesión en {servicio.nombre}"
            + (f" ({motivo})." if motivo else " a tiempo.")
        )
    formulario = {
        "grant_type": "authorization_code",
        "code": recibido["code"],
        "redirect_uri": vuelta,
        "client_id": client_id,
        "code_verifier": verificador,
    }
    if secreto:
        formulario["client_secret"] = secreto
    return _con_vencimiento(_pedir_token(servicio, formulario))


def renovar(servicio: Servicio, client_id: str, refresco: str, secreto: str = "") -> dict[str, Any]:
    """Un acceso nuevo con el de renovación. El de renovación puede cambiar."""
    formulario = {
        "grant_type": "refresh_token",
        "refresh_token": refresco,
        "client_id": client_id,
    }
    if secreto:
        formulario["client_secret"] = secreto
    nuevo = _con_vencimiento(_pedir_token(servicio, formulario))
    nuevo.setdefault("refresh_token", refresco)
    return nuevo


def _pedir_token(servicio: Servicio, formulario: dict[str, str]) -> dict[str, Any]:
    try:
        codigo, datos = pedir("POST", servicio.token, formulario=formulario)
    except SinConexion as error:
        raise SinAcceso(f"No pude conectarme con {servicio.nombre} ({error}).") from error
    if not isinstance(datos, dict) or "access_token" not in datos:
        detalle = (
            (datos.get("error_description") or datos.get("error"))
            if isinstance(datos, dict)
            else codigo
        )
        raise SinAcceso(f"{servicio.nombre} no dio acceso: {detalle}")
    return dict(datos)


class SinConexion(Exception):
    """No se pudo hablar con el servicio (red, tiempo). Mensaje corto."""


def pedir(
    metodo: str,
    url: str,
    acceso: str = "",
    json_: Any = None,
    formulario: dict[str, str] | None = None,
    datos: bytes | None = None,
    cabeceras: dict[str, str] | None = None,
    espera: float = 30,
) -> tuple[int, Any]:
    """(código, respuesta) de una API JSON. Los errores HTTP no se lanzan: se
    devuelven con su cuerpo, que es donde el servicio explica qué pasó."""
    import urllib.error
    import urllib.request

    todas = {"Accept": "application/json", **(cabeceras or {})}
    cuerpo = datos
    if acceso:
        todas["Authorization"] = f"Bearer {acceso}"
    if json_ is not None:
        cuerpo = json.dumps(json_).encode()
        todas["Content-Type"] = "application/json"
    elif formulario is not None:
        cuerpo = urllib.parse.urlencode(formulario).encode()
        todas["Content-Type"] = "application/x-www-form-urlencoded"
    pedido = urllib.request.Request(url, data=cuerpo, headers=todas, method=metodo)
    try:
        with urllib.request.urlopen(pedido, timeout=espera) as respuesta:  # noqa: S310
            codigo, crudo = respuesta.status, respuesta.read()
    except urllib.error.HTTPError as error:
        codigo, crudo = error.code, error.read()
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise SinConexion(str(getattr(error, "reason", error))) from error
    try:
        return codigo, json.loads(crudo) if crudo else None
    except ValueError:
        return codigo, crudo.decode("utf-8", errors="replace")


def _con_vencimiento(tokens: dict[str, Any]) -> dict[str, Any]:
    # Un minuto antes, para no usar uno que vence en el camino.
    tokens["vence"] = time.time() + int(tokens.get("expires_in", 3600)) - 60
    return tokens


def guardar(archivo: Path, datos: dict[str, Any]) -> None:
    """Sólo el usuario puede leerlo: tiene el permiso de entrar a su cuenta."""
    archivo.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(archivo, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as abierto:
        json.dump(datos, abierto)


def leer(archivo: Path) -> dict[str, Any] | None:
    try:
        return dict(json.loads(archivo.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None
