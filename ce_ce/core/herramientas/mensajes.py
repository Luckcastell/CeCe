"""Mails y WhatsApp (23/09/2026), y mandar mails por Gmail (28/09/2026).

`redactar_mail` y `redactar_whatsapp` abren el programa de correo (un
`mailto:`), Gmail o WhatsApp (`wa.me`) con el mensaje ya escrito: enviar es un
clic del usuario, por eso no son destructivas ni salen a internet solas.

`mandar_mail` manda de verdad, por la API de Gmail, y por eso **pide la
contraseña** con el destinatario, el asunto y el texto a la vista. La
dirección sale de la agenda de Cece, de los contactos de Google o del pedido
del usuario: **nunca del modelo** (una vez inventó un teléfono para WhatsApp).
"""

from __future__ import annotations

import re
import time
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from ce_ce.core.cerebro.normalizar import plano
from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.core.herramientas.nube import SinNube
from ce_ce.core.memoria import Contacto, Memoria, SinMemoria

Abrir = Callable[[str], None]

_DIRECCION = re.compile(r"[\w.+'-]+@[\w-]+(\.[\w-]+)*\.[a-z]{2,}", re.IGNORECASE)
# El destinatario encontrado vale un rato: la contraseña se pide con él a la vista.
_VIGENCIA_S = 120


@dataclass(frozen=True)
class Persona:
    """Un contacto de Google: su nombre y sus mails (el principal, primero)."""

    nombre: str
    mails: tuple[str, ...]


class Correo(Protocol):
    def falta(self) -> str | None:
        """Por qué no se puede mandar ahora (sin conectar, sin permiso), o None."""

    def personas(self) -> list[Persona]: ...
    def mandar(self, nombre: str, direccion: str, asunto: str, texto: str) -> None: ...


def dicha_en(direccion: str, pedido: str) -> bool:
    """¿La dijo el usuario? También dictada: «juan arroba gmail punto com»."""
    junto = re.sub(r"\s+", "", re.sub(r"\barroba\b", "@", re.sub(r"\bpunto\b", ".", pedido)))
    return plano(direccion) in pedido or plano(direccion) in junto


def buscar_persona(personas: list[Persona], nombre: str) -> list[Persona]:
    """Por el nombre completo o por algunas de sus palabras («Ana», «Ana García»)."""
    buscado = plano(nombre).strip()
    con_mail = [p for p in personas if p.mails]
    iguales = [p for p in con_mail if plano(p.nombre) == buscado]
    if iguales:
        return iguales
    palabras = set(buscado.split())
    return [p for p in con_mail if palabras and palabras <= set(plano(p.nombre).split())]


def direccion_de_mail(para: str, asunto: str, texto: str) -> str:
    destinatario = para if "@" in para else ""
    consulta = urllib.parse.urlencode(
        {"subject": asunto, "body": texto}, quote_via=urllib.parse.quote
    )
    return f"mailto:{urllib.parse.quote(destinatario, safe='@')}?{consulta}"


def direccion_de_gmail(para: str, asunto: str, texto: str) -> str:
    """El redactor de Gmail en el navegador, con todo escrito."""
    datos = {"view": "cm", "fs": "1", "su": asunto, "body": texto}
    if "@" in para:
        datos["to"] = para
    return "https://mail.google.com/mail/?" + urllib.parse.urlencode(
        datos, quote_via=urllib.parse.quote
    )


def direccion_de_whatsapp(texto: str, telefono: str = "") -> str:
    """Con número (de la agenda, nunca del modelo: una vez inventó uno), el chat
    de esa persona en WhatsApp Web; sin número, el usuario elige el contacto."""
    if telefono:
        return f"https://web.whatsapp.com/send?phone={telefono}&text={urllib.parse.quote(texto)}"
    return f"https://wa.me/?text={urllib.parse.quote(texto)}"


def normalizar_telefono(telefono: str) -> str:
    """Sólo dígitos, con el código de país que pide WhatsApp. Un celular
    argentino dicho como se dice acá («11 2345 6789») lleva 549 adelante."""
    digitos = re.sub(r"\D", "", telefono)
    if len(digitos) == 10:
        return "549" + digitos
    if len(digitos) == 12 and digitos.startswith("54") and not digitos.startswith("549"):
        return "549" + digitos[2:]
    return digitos


def herramientas_de_mensajes(
    abrir: Abrir, memoria: Memoria | None = None, correo: Correo | None = None
) -> list[Herramienta]:
    encontrados: dict[str, tuple[float, tuple[str, str] | str]] = {}
    pedido = [""]

    def de_la_agenda(nombre: str) -> Contacto | None:
        return memoria.contacto(nombre) if memoria is not None and nombre else None

    def de_google() -> list[Persona]:
        """Los contactos de Google, si se pueden ver; si no, ninguno."""
        if correo is None:
            return []
        try:
            return correo.personas()
        except SinNube:
            return []

    def destinatario(para: str) -> tuple[str, str] | str:
        """(nombre, dirección), o un texto para el modelo que dice qué falta."""
        para = para.strip()
        clave = plano(para)
        guardado = encontrados.get(clave)
        if guardado and time.monotonic() - guardado[0] < _VIGENCIA_S:
            return guardado[1]
        resultado = _destinatario(para)
        if not isinstance(resultado, str):
            encontrados[clave] = (time.monotonic(), resultado)
        return resultado

    def _destinatario(para: str) -> tuple[str, str] | str:
        if not para:
            return "Falta a quién: preguntale al usuario."
        if _DIRECCION.fullmatch(para):
            conocidas = [c.mail for c in (memoria.contactos() if memoria else [])]
            conocidas += [m for p in de_google() for m in p.mails]
            if plano(para) in {plano(m) for m in conocidas if m} or dicha_en(para, pedido[0]):
                return "", para
            return (
                f"No mando a {para}: el usuario no dijo esa dirección y no está en sus "
                "contactos. Nunca inventes una dirección: preguntale cuál es (que la escriba)."
            )
        contacto = de_la_agenda(para)
        if contacto is not None and contacto.mail:
            return contacto.nombre, contacto.mail
        if correo is not None and correo.falta() is None:
            try:
                candidatos = buscar_persona(correo.personas(), para)
            except SinNube as error:
                return str(error)
            if len({p.mails[0].casefold() for p in candidatos}) == 1:
                return candidatos[0].nombre, candidatos[0].mails[0]
            if candidatos:
                lista = "; ".join(f"{p.nombre} ({p.mails[0]})" for p in candidatos[:8])
                return f"Hay varios contactos que se llaman así: {lista}. Preguntale a cuál."
        return (
            f"No tengo el mail de {para}: no está en la agenda de Cece ni en los contactos de "
            "Google. Preguntale la dirección; si te la da, guardala con guardar_contacto."
        )

    def recordar_pedido(argumentos: dict[str, Any], dicho: str) -> dict[str, Any]:
        pedido[0] = dicho
        return argumentos

    def mandar_mail(para: str, asunto: str, texto: str) -> str:
        if correo is None:
            return "Gmail no está disponible."
        if (problema := correo.falta()) is not None:
            return f"{problema} Mientras tanto, se puede dejar escrito con redactar_mail."
        quien = destinatario(para)
        if isinstance(quien, str):
            return quien
        nombre, direccion = quien
        try:
            correo.mandar(nombre, direccion, asunto.strip(), texto.strip())
        except SinNube as error:
            return f"No se mandó. {error}"
        encontrados.clear()
        a_quien = f"{nombre} ({direccion})" if nombre else direccion
        return f"Listo: mandé el mail a {a_quien} por Gmail. Quedó en Enviados."

    def comprobar_envio(para: str, asunto: str, texto: str) -> str | None:
        if correo is None:
            return "Gmail no está disponible."
        if (problema := correo.falta()) is not None:
            return f"{problema} Mientras tanto, se puede dejar escrito con redactar_mail."
        quien = destinatario(para)
        return quien if isinstance(quien, str) else None

    def describir_envio(para: str, asunto: str, texto: str) -> str:
        quien = destinatario(para)
        a_quien = para
        if not isinstance(quien, str):
            a_quien = f"{quien[0]} <{quien[1]}>" if quien[0] else quien[1]
        cuerpo = texto.strip() if len(texto.strip()) <= 400 else texto.strip()[:400] + "…"
        return f"Mandar un mail por Gmail a {a_quien}, asunto «{asunto.strip()}»: «{cuerpo}»"

    def redactar_mail(asunto: str, texto: str, para: str = "", programa: bool | None = None) -> str:
        if "@" not in para and para.strip():
            contacto = de_la_agenda(para)
            if contacto is not None and contacto.mail:
                para = contacto.mail
            else:
                candidatos = buscar_persona(de_google(), para)
                if len({p.mails[0].casefold() for p in candidatos}) == 1:
                    para = candidatos[0].mails[0]
        falta = "" if "@" in para else " Falta elegir a quién (no tengo su dirección)."
        # Gmail de fábrica: es lo que usa el usuario, y su programa de correo
        # (Thunderbird) no está configurado (24/09/2026).
        if programa:
            abrir(direccion_de_mail(para, asunto, texto))
            donde = "en el programa de correo"
        else:
            abrir(direccion_de_gmail(para, asunto, texto))
            donde = "en Gmail, en el navegador"
        return (
            f"Dejé el mail escrito {donde}. Todavía NO se mandó: falta que el usuario lo "
            f"revise y toque Enviar.{falta}"
        )

    def redactar_whatsapp(texto: str, contacto: str = "") -> str:
        encontrado = de_la_agenda(contacto)
        if encontrado is not None and encontrado.telefono:
            abrir(direccion_de_whatsapp(texto, encontrado.telefono))
            return (
                f"Abrí el chat de {encontrado.nombre} en WhatsApp con el mensaje escrito. "
                "Todavía NO se mandó: falta que el usuario toque Enviar."
            )
        abrir(direccion_de_whatsapp(texto))
        falta = (
            f" No tengo el número de {contacto} en la agenda: si el usuario te lo dice, "
            "guardalo con guardar_contacto y la próxima vez se abre su chat directo."
            if contacto
            else ""
        )
        return (
            "Abrí WhatsApp con el mensaje escrito. Todavía NO se mandó: el usuario tiene "
            f"que elegir el contacto y tocar Enviar.{falta}"
        )

    def guardar_contacto(nombre: str, telefono: str = "", mail: str = "") -> str:
        if memoria is None:
            return "No tengo dónde guardar contactos."
        numero = normalizar_telefono(telefono) if telefono else ""
        try:
            guardado = memoria.guardar_contacto(nombre, numero, mail.strip())
        except (SinMemoria, ValueError) as motivo:
            return f"No lo guardé. {motivo}"
        return f"Guardé a {guardado.nombre} en la agenda ({_datos(guardado)})."

    def ver_contactos() -> str:
        contactos = memoria.contactos() if memoria is not None else []
        if not contactos:
            return "La agenda está vacía."
        return "Agenda: " + "; ".join(f"{c.nombre} ({_datos(c)})" for c in contactos)

    def comprobar_borrado(nombre: str) -> str | None:
        return None if de_la_agenda(nombre) is not None else f"No tengo a «{nombre}» en la agenda."

    def borrar_contacto(nombre: str) -> str:
        contacto = de_la_agenda(nombre)
        if contacto is None or memoria is None or not memoria.borrar_contacto(contacto.numero):
            return f"No tengo a «{nombre}» en la agenda."
        return f"Borré a {contacto.nombre} de la agenda."

    if correo is None:
        cuando_redactar = (
            "Deja un mail escrito en Gmail para que el usuario lo revise y lo mande. "
            "Usala cuando pidan mandar un mail, un correo o un Gmail. Nunca digas que "
            "lo mandaste: lo manda el usuario."
        )
        pedir_redactar: tuple[str, ...] = (
            r"\b(manda|escribi|envia)(le|me)? un (g?mail|correo|email)\b",
        )
    else:
        # Con Gmail, «mandale un mail» lo manda (mandar_mail); dejarlo escrito
        # es para cuando lo pide así.
        cuando_redactar = (
            "Deja un mail escrito en Gmail SIN mandarlo, para que el usuario lo revise: "
            "sólo si pide un borrador, dejarlo escrito o el programa de correo. Nunca "
            "digas que lo mandaste."
        )
        pedir_redactar = (
            r"\bborrador\b",
            r"\bdeja(me|lo)? (escrito|redactado)\b",
            r"\bredacta(me|le)? un (g?mail|correo|email)\b",
        )
    resultado = [
        Herramienta(
            nombre="redactar_mail",
            descripcion=cuando_redactar,
            parametros=(
                Parametro("asunto", "string", "El asunto del mail."),
                Parametro("texto", "string", "El cuerpo del mail, ya redactado."),
                Parametro("para", "string", "La dirección de correo, si se sabe.", False),
                Parametro("programa", "boolean", "true sólo si pide el programa de correo.", False),
            ),
            ejecutar=redactar_mail,
            destructiva=False,
            disparadores=pedir_redactar,
            describir=lambda asunto, texto, para="", programa=None: (
                f"Dejar escrito un mail «{asunto}»" + ("" if programa else " en Gmail")
            ),
        ),
        Herramienta(
            nombre="redactar_whatsapp",
            descripcion=(
                "Abre WhatsApp con un mensaje ya escrito, en el chat del contacto si está en "
                "la agenda; el usuario lo manda. Usala cuando pidan mandar un WhatsApp. "
                "Nunca digas que lo mandaste."
            ),
            parametros=(
                Parametro("texto", "string", "El mensaje, ya redactado."),
                Parametro("contacto", "string", "A quién, por su nombre.", False),
            ),
            ejecutar=redactar_whatsapp,
            destructiva=False,
            disparadores=(r"\bwhatsapp\b", r"\b(manda|envia)(le|me)? un mensaje\b"),
            describir=lambda texto, contacto="": (
                "Dejar escrito un WhatsApp"
                + (f" para {contacto}" if contacto else "")
                + f": «{texto[:60]}»"
            ),
        ),
        Herramienta(
            nombre="guardar_contacto",
            descripcion=(
                "Guarda (o completa) un contacto en la agenda de Cece: su nombre y su "
                "teléfono o su mail, tal como los dijo el usuario. Nunca inventes datos."
            ),
            parametros=(
                Parametro("nombre", "string", "El nombre del contacto."),
                Parametro("telefono", "string", "El teléfono, como lo dijo el usuario.", False),
                Parametro("mail", "string", "Su dirección de mail.", False),
            ),
            ejecutar=guardar_contacto,
            destructiva=False,
            disparadores=(
                r"\b(guarda|agenda|anota)(me)? (el (numero|telefono|mail|correo) de|a )",
            ),
            describir=lambda nombre, telefono="", mail="": f"Guardar a {nombre} en la agenda",
        ),
        Herramienta(
            nombre="ver_contactos",
            descripcion="Los contactos guardados en la agenda de Cece, con teléfono y mail.",
            ejecutar=ver_contactos,
            destructiva=False,
            describir=lambda: "Mirar la agenda",
        ),
        Herramienta(
            nombre="borrar_contacto",
            descripcion="Borra un contacto de la agenda de Cece. Requiere confirmación.",
            parametros=(Parametro("nombre", "string", "El nombre del contacto."),),
            ejecutar=borrar_contacto,
            destructiva=True,
            describir=lambda nombre: f"Borrar a {nombre} de la agenda",
            comprobar=comprobar_borrado,
        ),
    ]
    if correo is not None:
        resultado.append(
            Herramienta(
                nombre="mandar_mail",
                descripcion=(
                    "Manda un mail de verdad por el Gmail del usuario (confirma con la "
                    "contraseña, viendo a quién y qué). Usala cuando pidan mandarle o "
                    "escribirle un mail a alguien. «para»: el nombre del contacto, o la "
                    "dirección tal como la dijo el usuario; nunca inventes una."
                ),
                parametros=(
                    Parametro("para", "string", "A quién: su nombre («Ana») o su dirección."),
                    Parametro("asunto", "string", "El asunto, corto."),
                    Parametro("texto", "string", "El cuerpo del mail, ya redactado."),
                ),
                ejecutar=mandar_mail,
                internet=True,
                comprobar=comprobar_envio,
                describir=describir_envio,
                ajustar=recordar_pedido,
                disparadores=(
                    r"\b(manda|escribi|envia)(le|me|selo|sela)? (un|el|este|ese) "
                    r"(g?mail|correo|email)\b",
                    r"\b(manda|envia)(le|selo|sela)? por (g?mail|correo|email)\b",
                ),
            )
        )
    return resultado


def _datos(contacto: Contacto) -> str:
    datos = [f"+{contacto.telefono}" if contacto.telefono else "", contacto.mail]
    return ", ".join(d for d in datos if d) or "sin datos"
