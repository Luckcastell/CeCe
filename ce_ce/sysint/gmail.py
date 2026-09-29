"""Mandar mails por Gmail, con los contactos de Google (28/09/2026).

Los contactos traen también los teléfonos: WhatsApp abre el chat de un
contacto de Google aunque no esté en la agenda de Cece.

Con la cuenta de Google de Cece (`sysint/google.py`): el permiso de Gmail es
sólo para mandar, y los contactos se leen de la API de People (los guardados
y los «otros contactos»). Los guardados también se agendan, se cambian y se
borran (28/09/2026); los «otros contactos», la API no deja tocarlos. Sin el
remitente: Gmail pone el de la cuenta. Lo mandado queda en Enviados, como si
lo hubiera mandado el usuario.
"""

from __future__ import annotations

import base64
import time
from collections.abc import Callable
from email.headerregistry import Address
from email.message import EmailMessage
from typing import Any

from ce_ce.core.herramientas.mensajes import Persona, normalizar_telefono
from ce_ce.sysint.google import (
    CONTACTOS,
    CONTACTOS_LECTURA,
    GMAIL,
    OTROS_CONTACTOS,
    CuentaDeGoogle,
)

MANDAR = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
PEOPLE = "https://people.googleapis.com/v1"
CAMPOS = "names,emailAddresses,phoneNumbers"
SERVICIO = "Contactos de Google (People API)"
# Los contactos cambian poco: se piden cada tanto.
VIGENCIA_DE_LOS_CONTACTOS_S = 10 * 60
# Hasta cuántas páginas de 1000 (para no quedarse en un bucle si la API falla).
PAGINAS = 10


class GmailDeGoogle:
    def __init__(self, cuenta: CuentaDeGoogle | None = None) -> None:
        self.cuenta = cuenta or CuentaDeGoogle()
        self._contactos: tuple[float, list[Persona]] = (0.0, [])

    def falta(self) -> str | None:
        return self.cuenta.falta_permiso(GMAIL)

    def falta_edicion(self) -> str | None:
        """Por qué no se pueden editar los contactos de Google, o None."""
        return self.cuenta.falta_permiso(CONTACTOS)

    def conectado(self) -> bool:
        return self.cuenta.conectada()

    def agendar(self, nombre: str, telefonos: tuple[str, ...], mails: tuple[str, ...]) -> None:
        cuerpo = {
            "names": [{"unstructuredName": nombre}],
            "phoneNumbers": [{"value": t} for t in telefonos],
            "emailAddresses": [{"value": m} for m in mails],
        }
        self.cuenta.api(
            "POST", f"{PEOPLE}/people:createContact?personFields={CAMPOS}",
            json_=cuerpo, servicio=SERVICIO,
        )  # fmt: skip
        self._contactos = (0.0, [])

    def modificar(
        self,
        recurso: str,
        nombre: str | None = None,
        telefonos: tuple[str, ...] | None = None,
        mails: tuple[str, ...] | None = None,
    ) -> None:
        """Lo que es None no se toca. Los teléfonos y mails que quedan conservan
        lo que tenían en Google (el tipo: celular, casa, trabajo…)."""
        actual = self.cuenta.api(
            "GET", f"{PEOPLE}/{recurso}?personFields={CAMPOS}", servicio=SERVICIO
        ) or {}  # fmt: skip
        cuerpo: dict[str, Any] = {"etag": actual.get("etag", "")}
        campos = []
        if nombre is not None:
            cuerpo["names"] = [{"unstructuredName": nombre}]
            campos.append("names")
        if telefonos is not None:
            cuerpo["phoneNumbers"] = _conservando(
                actual.get("phoneNumbers") or [], telefonos, normalizar_telefono
            )
            campos.append("phoneNumbers")
        if mails is not None:
            cuerpo["emailAddresses"] = _conservando(
                actual.get("emailAddresses") or [], mails, str.casefold
            )
            campos.append("emailAddresses")
        if not campos:
            return
        self.cuenta.api(
            "PATCH", f"{PEOPLE}/{recurso}:updateContact?updatePersonFields={','.join(campos)}",
            json_=cuerpo, servicio=SERVICIO,
        )  # fmt: skip
        self._contactos = (0.0, [])

    def borrar(self, recurso: str) -> None:
        self.cuenta.api("DELETE", f"{PEOPLE}/{recurso}:deleteContact", servicio=SERVICIO)
        self._contactos = (0.0, [])

    def mandar(self, nombre: str, direccion: str, asunto: str, texto: str) -> None:
        mensaje = EmailMessage()
        usuario, _, dominio = direccion.partition("@")
        mensaje["To"] = Address(display_name=nombre, username=usuario, domain=dominio)
        mensaje["Subject"] = asunto
        mensaje.set_content(texto)
        crudo = base64.urlsafe_b64encode(mensaje.as_bytes()).decode("ascii")
        self.cuenta.api("POST", MANDAR, json_={"raw": crudo}, servicio="Gmail")

    def personas(self) -> list[Persona]:
        momento, guardadas = self._contactos
        if guardadas and time.monotonic() - momento < VIGENCIA_DE_LOS_CONTACTOS_S:
            return guardadas
        personas: list[Persona] = []
        if self.cuenta.tiene_permiso(CONTACTOS) or self.cuenta.tiene_permiso(CONTACTOS_LECTURA):
            personas += self._paginas(
                f"{PEOPLE}/people/me/connections?personFields={CAMPOS}&pageSize=1000",
                "connections",
            )
        if self.cuenta.tiene_permiso(OTROS_CONTACTOS):
            personas += self._paginas(
                f"{PEOPLE}/otherContacts?readMask={CAMPOS}&pageSize=1000",
                "otherContacts",
            )
        self._contactos = (time.monotonic(), personas)
        return personas

    def _paginas(self, url: str, campo: str) -> list[Persona]:
        personas: list[Persona] = []
        pagina = ""
        for _ in range(PAGINAS):
            datos = self.cuenta.api(
                "GET", url + (f"&pageToken={pagina}" if pagina else ""),
                servicio=SERVICIO,
            )  # fmt: skip
            personas += [p for item in (datos or {}).get(campo, []) if (p := _persona(item))]
            pagina = str((datos or {}).get("nextPageToken") or "")
            if not pagina:
                break
        return personas


def _conservando(
    antes: list[dict[str, Any]], valores: tuple[str, ...], clave: Callable[[str], str]
) -> list[dict[str, Any]]:
    """Cada valor, con lo que tenía en Google si ya estaba (su tipo, si es el
    principal); los nuevos, sólo con el valor."""
    viejos: dict[str, dict[str, Any]] = {}
    for entrada in antes:
        for dato in (entrada.get("value"), entrada.get("canonicalForm")):
            if dato:
                viejos.setdefault(clave(str(dato)), entrada)
    resultado = []
    for valor in valores:
        vieja = viejos.get(clave(valor))
        resultado.append(
            {k: v for k, v in vieja.items() if k != "metadata"} if vieja else {"value": valor}
        )
    return resultado


def _principal_primero(valores: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(valores, key=lambda v: not (v.get("metadata") or {}).get("primary"))


def _persona(item: dict[str, Any]) -> Persona | None:
    mails = [
        str(m["value"]) for m in _principal_primero(item.get("emailAddresses") or [])
        if m.get("value")
    ]  # fmt: skip
    # El número con el código de país (+54…), si Google lo entendió; si no, como
    # se agendó («011 15…»): normalizar_telefono lo arregla.
    telefonos = [
        str(n.get("canonicalForm") or n["value"])
        for n in _principal_primero(item.get("phoneNumbers") or [])
        if n.get("value")
    ]
    nombres = item.get("names") or []
    nombre = str(nombres[0].get("displayName") or "") if nombres else ""
    # Sólo los guardados («people/…») se editan: los «otros contactos», no.
    recurso = str(item.get("resourceName") or "")
    recurso = recurso if recurso.startswith("people/") else ""
    if not mails and not telefonos:
        # Un contacto guardado sólo con el nombre: se lo puede completar o borrar.
        return Persona(nombre, recurso=recurso) if nombre and recurso else None
    # Un «otro contacto» sin nombre: se lo encuentra por la dirección.
    respaldo = mails[0].split("@")[0] if mails else telefonos[0]
    return Persona(nombre or respaldo, tuple(mails), tuple(telefonos), recurso)
