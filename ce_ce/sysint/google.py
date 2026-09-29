"""La cuenta de Google de Cece: una conexión para Drive, Calendar, Tasks y Gmail.

(27/09/2026; Gmail y los contactos, 28/09/2026; editar los contactos, también.)

Con el proyecto propio del usuario en Google Cloud («En prueba»; ver
`sysint/google_drive.py`). Los permisos van juntos en un solo acceso: así,
el vencimiento de cada 7 días es una sola reconexión, no una por servicio.

Un acceso de antes (sólo Drive) sigue sirviendo para Drive; para Calendar y
Tasks hay que reconectar, y el mensaje lo dice (`falta_permiso`).
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ce_ce.core import paths
from ce_ce.core.herramientas.nube import SinNube
from ce_ce.sysint import oauth

DRIVE = "https://www.googleapis.com/auth/drive"
# Los eventos de los calendarios (ver, crear, borrar). No el calendario entero
# (compartirlo, crear calendarios): no hace falta.
CALENDAR = "https://www.googleapis.com/auth/calendar.events"
TASKS = "https://www.googleapis.com/auth/tasks"
# Qué calendarios tiene el usuario (sólo verlos): sin esto, se ve sólo el
# principal, y un evento del jueves en otro calendario «no existía» (28/09/2026).
CALENDARIOS = "https://www.googleapis.com/auth/calendar.calendarlist.readonly"
# Gmail: sólo mandar (no leer el correo). Los contactos guardados, verlos y
# editarlos (agendar, cambiar, borrar: 28/09/2026); los «otros contactos» (a
# quienes se les escribió alguna vez), sólo verlos.
GMAIL = "https://www.googleapis.com/auth/gmail.send"
CONTACTOS = "https://www.googleapis.com/auth/contacts"
# El de antes: con él se siguen leyendo, hasta que se reconecte.
CONTACTOS_LECTURA = "https://www.googleapis.com/auth/contacts.readonly"
OTROS_CONTACTOS = "https://www.googleapis.com/auth/contacts.other.readonly"
PERMISOS = (DRIVE, CALENDAR, CALENDARIOS, TASKS, GMAIL, CONTACTOS, OTROS_CONTACTOS)
NOMBRES = {
    DRIVE: "Drive", CALENDAR: "Calendar", CALENDARIOS: "la lista de calendarios",
    TASKS: "Tareas", GMAIL: "mandar mails con Gmail", CONTACTOS: "editar los contactos",
    OTROS_CONTACTOS: "los otros contactos",
}  # fmt: skip

SERVICIO = oauth.Servicio(
    nombre="Google",
    autorizar="https://accounts.google.com/o/oauth2/v2/auth",
    token="https://oauth2.googleapis.com/token",
    permisos=" ".join(PERMISOS),
    anfitrion="127.0.0.1",
    # Sin «offline» no da acceso de renovación; «consent», para que lo dé
    # también si ya se había autorizado antes (y para sumar permisos nuevos).
    extra=(("access_type", "offline"), ("prompt", "consent")),
)


def _archivo() -> Path:
    """`google.json`. Antes era `google_drive.json` (sólo Drive): se renombra."""
    nuevo = paths.data_dir() / "google.json"
    viejo = paths.data_dir() / "google_drive.json"
    if viejo.exists() and not nuevo.exists():
        viejo.rename(nuevo)
    return nuevo


class CuentaDeGoogle:
    def __init__(
        self,
        pedir: Callable[..., tuple[int, Any]] = oauth.pedir,
        archivo: Callable[[], Path] = _archivo,
    ) -> None:
        self._pedir = pedir
        self._archivo = archivo

    def conectada(self) -> bool:
        return oauth.leer(self._archivo()) is not None

    def estado(self) -> str:
        datos = oauth.leer(self._archivo())
        if not datos:
            return "Sin conectar"
        faltan = [NOMBRES[p] for p in PERMISOS if not self.tiene_permiso(p)]
        extra = f" (falta permiso para {', '.join(faltan)}: tocá Reconectar)" if faltan else ""
        return f"Conectada: {datos.get('cuenta') or 'tu cuenta'}{extra}"

    def tiene_permiso(self, permiso: str) -> bool:
        datos = oauth.leer(self._archivo()) or {}
        # Un acceso guardado antes del 27/09/2026 no anotaba los permisos: era
        # sólo Drive.
        concedidos = str(datos.get("scope") or DRIVE).split()
        return permiso in concedidos

    def falta_permiso(self, permiso: str) -> str | None:
        """Un texto para el modelo si no se puede usar ese permiso, o None."""
        if not self.conectada():
            return "Google no está conectado (Preferencias → Cuentas → Google)."
        if not self.tiene_permiso(permiso):
            return (
                f"Cece todavía no tiene permiso para {NOMBRES[permiso]} de Google: hay que "
                "prender su API en el proyecto de Google Cloud y tocar Reconectar en "
                "Preferencias → Cuentas → Google."
            )
        return None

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
        datos: dict[str, Any] = {
            "client_id": client_id.strip(),
            "secreto": secreto.strip(),
            **{k: tokens[k] for k in ("access_token", "refresh_token", "vence") if k in tokens},
            # Los que dio de verdad: el usuario puede destildar alguno.
            "scope": str(tokens.get("scope") or " ".join(PERMISOS)),
        }
        oauth.guardar(self._archivo(), datos)
        yo = self.api("GET", "https://www.googleapis.com/drive/v3/about?fields=user")
        usuario = (yo or {}).get("user") or {}
        cuenta = str(usuario.get("emailAddress") or usuario.get("displayName") or "tu cuenta")
        # Para avisar antes de que venza (proyecto «En prueba»: 7 días).
        oauth.guardar(self._archivo(), {**datos, "cuenta": cuenta, "conectada_el": time.time()})
        return cuenta

    def reconectar(self, abrir: Callable[[str], Any]) -> str:
        """Con el Client ID y el secreto ya guardados: para el vencimiento
        semanal y para sumar permisos, sin volver a pegar nada."""
        datos = oauth.leer(self._archivo())
        if not datos or not datos.get("client_id") or not datos.get("secreto"):
            raise SinNube("No hay datos guardados de tu app de Google: conectala de nuevo.")
        return self.conectar(str(datos["client_id"]), str(datos["secreto"]), abrir)

    def desconectar(self) -> None:
        self._archivo().unlink(missing_ok=True)

    def necesita_reconectar(self, en_prueba: bool = True) -> bool:
        """Para mostrar «Reconectar» sólo cuando sirve: falta un permiso, Google
        ya rechazó la conexión, o (proyecto «En prueba») vence en menos de un día."""
        datos = oauth.leer(self._archivo())
        if not datos:
            return False
        if datos.get("vencida") or not all(self.tiene_permiso(p) for p in PERMISOS):
            return True
        conectada_el = datos.get("conectada_el")
        return bool(
            en_prueba and conectada_el is not None
            and time.time() >= float(conectada_el) + 6 * 24 * 3600
        )  # fmt: skip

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

    def acceso(self, renovar: bool = False) -> str:
        datos = oauth.leer(self._archivo())
        if datos is None:
            raise SinNube("Google no está conectado (Preferencias → Cuentas → Google).")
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
            oauth.guardar(self._archivo(), {**datos, "vencida": True})  # para Preferencias
            raise SinNube(
                "Google pidió volver a conectar la cuenta (Preferencias → Cuentas → Google → "
                "Reconectar). Con el proyecto «En prueba», pasa cada 7 días."
            ) from error
        datos |= {k: nuevos[k] for k in ("access_token", "refresh_token", "vence") if k in nuevos}
        oauth.guardar(self._archivo(), datos)
        return str(datos["access_token"])

    def api(
        self, metodo: str, url: str, esperado: tuple[int, ...] = (200,), servicio: str = "Google",
        **kw: Any,
    ) -> Any:  # fmt: skip
        try:
            codigo, datos = self._pedir(metodo, url, acceso=self.acceso(), **kw)
            if codigo == 401:
                codigo, datos = self._pedir(metodo, url, acceso=self.acceso(renovar=True), **kw)
        except oauth.SinConexion as error:
            raise SinNube(f"No pude conectarme con {servicio} ({error}).") from error
        if codigo not in esperado:
            texto = motivo(datos, codigo)
            if "has not been used in project" in texto or "it is disabled" in texto:
                # La API no está prendida en el proyecto del usuario: reconectar no
                # sirve (visto con Calendar y Tasks, 28/09/2026).
                enlace = re.search(r"https://console\.developers\.google\.com/\S+?(?=\s|$)", texto)
                raise SinNube(
                    f"La API de {servicio} no está habilitada en tu proyecto de Google Cloud: "
                    "habilitala"
                    + (f" en {enlace[0].rstrip('.')}" if enlace else "")
                    + " (si recién la habilitaste, esperá unos minutos)."
                )
            raise SinNube(f"{servicio} respondió con un error: {texto}.")
        return datos


def motivo(datos: Any, codigo: int) -> str:
    if isinstance(datos, dict):
        error = datos.get("error")
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])
    return f"código {codigo}"
