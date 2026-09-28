"""Mandar mails por Gmail, con los contactos de Google (28/09/2026).

Con la cuenta de Google de Cece (`sysint/google.py`): el permiso de Gmail es
sólo para mandar, y los contactos se leen de la API de People (los guardados
y los «otros contactos»). Sin el remitente: Gmail pone el de la cuenta. Lo
mandado queda en Enviados, como si lo hubiera mandado el usuario.
"""

from __future__ import annotations

import base64
import time
from email.headerregistry import Address
from email.message import EmailMessage
from typing import Any

from ce_ce.core.herramientas.mensajes import Persona
from ce_ce.sysint.google import CONTACTOS, GMAIL, OTROS_CONTACTOS, CuentaDeGoogle

MANDAR = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
PEOPLE = "https://people.googleapis.com/v1"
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
        if self.cuenta.tiene_permiso(CONTACTOS):
            personas += self._paginas(
                f"{PEOPLE}/people/me/connections?personFields=names,emailAddresses&pageSize=1000",
                "connections",
            )
        if self.cuenta.tiene_permiso(OTROS_CONTACTOS):
            personas += self._paginas(
                f"{PEOPLE}/otherContacts?readMask=names,emailAddresses&pageSize=1000",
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
                servicio="Contactos de Google (People API)",
            )  # fmt: skip
            personas += [p for item in (datos or {}).get(campo, []) if (p := _persona(item))]
            pagina = str((datos or {}).get("nextPageToken") or "")
            if not pagina:
                break
        return personas


def _persona(item: dict[str, Any]) -> Persona | None:
    mails = [
        str(m["value"])
        for m in sorted(
            item.get("emailAddresses") or [],
            key=lambda m: not (m.get("metadata") or {}).get("primary"),
        )
        if m.get("value")
    ]
    if not mails:
        return None
    nombres = item.get("names") or []
    nombre = str(nombres[0].get("displayName") or "") if nombres else ""
    # Un «otro contacto» sin nombre: se lo encuentra por la dirección.
    return Persona(nombre or mails[0].split("@")[0], tuple(mails))
