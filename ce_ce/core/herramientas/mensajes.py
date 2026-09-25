"""Mails y WhatsApp: Cece los deja escritos y los manda el usuario (23/09/2026).

Abre el programa de correo (un `mailto:`) o WhatsApp (`wa.me`) con el mensaje
ya escrito. Enviar es un clic del usuario: Cece nunca manda nada sola, por eso
no son destructivas ni salen a internet por su cuenta.
"""

from __future__ import annotations

import re
import urllib.parse
from collections.abc import Callable

from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.core.memoria import Contacto, Memoria, SinMemoria

Abrir = Callable[[str], None]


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


def herramientas_de_mensajes(abrir: Abrir, memoria: Memoria | None = None) -> list[Herramienta]:
    def de_la_agenda(nombre: str) -> Contacto | None:
        return memoria.contacto(nombre) if memoria is not None and nombre else None

    def redactar_mail(asunto: str, texto: str, para: str = "", programa: bool | None = None) -> str:
        if "@" not in para:
            contacto = de_la_agenda(para)
            if contacto is not None and contacto.mail:
                para = contacto.mail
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

    return [
        Herramienta(
            nombre="redactar_mail",
            descripcion=(
                "Deja un mail escrito en Gmail para que el usuario lo revise y lo mande. "
                "Usala cuando pidan mandar un mail, un correo o un Gmail. Nunca digas que "
                "lo mandaste: lo manda el usuario."
            ),
            parametros=(
                Parametro("asunto", "string", "El asunto del mail."),
                Parametro("texto", "string", "El cuerpo del mail, ya redactado."),
                Parametro("para", "string", "La dirección de correo, si se sabe.", False),
                Parametro("programa", "boolean", "true sólo si pide el programa de correo.", False),
            ),
            ejecutar=redactar_mail,
            destructiva=False,
            disparadores=(r"\b(manda|escribi|envia)(le|me)? un (g?mail|correo|email)\b",),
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


def _datos(contacto: Contacto) -> str:
    datos = [f"+{contacto.telefono}" if contacto.telefono else "", contacto.mail]
    return ", ".join(d for d in datos if d) or "sin datos"
