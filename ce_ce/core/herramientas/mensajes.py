"""Mails y WhatsApp (23/09/2026), y mandar mails por Gmail (28/09/2026).

`redactar_mail` y `redactar_whatsapp` abren el programa de correo (un
`mailto:`), Gmail o WhatsApp (`wa.me`) con el mensaje ya escrito: enviar es un
clic del usuario, por eso no son destructivas ni salen a internet solas.

`mandar_mail` manda de verdad, por la API de Gmail, y por eso **pide la
contraseña** con el destinatario, el asunto y el texto a la vista. La
dirección sale de la agenda de Cece, de los contactos de Google o del pedido
del usuario: **nunca del modelo** (una vez inventó un teléfono para WhatsApp).

Con Google, los contactos se agendan, se cambian y se borran allá
(28/09/2026): agendar no pide la contraseña (no pisa nada: si ya existe, lo
dice); cambiar y borrar, sí, con el contacto y sus datos a la vista. Un
teléfono o un mail nuevo tiene que haberlo dicho el usuario.
"""

from __future__ import annotations

import csv
import re
import time
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Protocol

from ce_ce.core.cerebro.normalizar import plano
from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.core.herramientas.nube import SinNube
from ce_ce.core.memoria import Contacto, Memoria, SinMemoria
from ce_ce.sysint.procesos import carpeta_de_documentos

Abrir = Callable[[str], None]

_DIRECCION = re.compile(r"[\w.+'-]+@[\w-]+(\.[\w-]+)*\.[a-z]{2,}", re.IGNORECASE)
# Más que esto no se dice en la charla (el modelo local escribe ~8 palabras
# por segundo): va a una planilla.
TOPE_EN_LA_CHARLA = 25
# Qué tienen que tener: el filtro de listar_contactos.
_FILTROS: dict[str, Callable[[Persona], bool]] = {
    "mail": lambda p: bool(p.mails),
    "telefono": lambda p: bool(p.telefonos),
    "los_dos": lambda p: bool(p.mails and p.telefonos),
    "mail_sin_telefono": lambda p: bool(p.mails and not p.telefonos),
    "telefono_sin_mail": lambda p: bool(p.telefonos and not p.mails),
}
_DICHO = {
    "mail": "con mail", "telefono": "con teléfono", "los_dos": "con mail y teléfono",
    "mail_sin_telefono": "con mail y sin teléfono", "telefono_sin_mail": "con teléfono y sin mail",
}  # fmt: skip
_NI_AGENDAR_NI_CAMBIAR = (
    r"^(?!.*\b(guarda|agrega|agenda|anota|borra|saca|quita|elimina|cambia|modifica"
    r"|actualiza|corregi|edita|reemplaza|suma)(le|me)?\b)"
)
_SUELTAS = {"a", "al", "el", "la", "los", "las", "mi", "mis", "de", "del", "y", "en"}
# El destinatario encontrado vale un rato: la contraseña se pide con él a la vista.
_VIGENCIA_S = 120


@dataclass(frozen=True)
class Persona:
    """Un contacto de Google: su nombre, sus mails y sus teléfonos (el
    principal, primero)."""

    nombre: str
    mails: tuple[str, ...] = ()
    telefonos: tuple[str, ...] = ()
    # Con qué se lo cambia o se lo borra en Google; vacío si no se puede (los
    # «otros contactos», a quienes sólo se les escribió).
    recurso: str = field(default="", compare=False)


class Correo(Protocol):
    def falta(self) -> str | None:
        """Por qué no se puede mandar ahora (sin conectar, sin permiso), o None."""

    def falta_edicion(self) -> str | None:
        """Por qué no se pueden agendar, cambiar ni borrar contactos, o None."""

    def conectado(self) -> bool: ...
    def personas(self) -> list[Persona]: ...
    def mandar(self, nombre: str, direccion: str, asunto: str, texto: str) -> None: ...
    def agendar(self, nombre: str, telefonos: tuple[str, ...], mails: tuple[str, ...]) -> None: ...

    def modificar(
        self,
        recurso: str,
        nombre: str | None = None,
        telefonos: tuple[str, ...] | None = None,
        mails: tuple[str, ...] | None = None,
    ) -> None:
        """Lo que es None queda como está."""

    def borrar(self, recurso: str) -> None: ...


def dicha_en(direccion: str, pedido: str) -> bool:
    """¿La dijo el usuario? También dictada: «juan arroba gmail punto com»."""
    junto = re.sub(r"\s+", "", re.sub(r"\barroba\b", "@", re.sub(r"\bpunto\b", ".", pedido)))
    return plano(direccion) in pedido or plano(direccion) in junto


def cual_de(nombre: str, opciones: list[str]) -> str:
    """La pregunta ya armada: con «Preguntale a cuál», qwen3:4b le hablaba a
    la persona («Preguntale a Ana si…», 3 de 3, 28/09/2026)."""
    lista = ", ".join(opciones[:-1]) + f" o {opciones[-1]}"
    return (
        f"hay {len(opciones)} contactos que se llaman así. Preguntale al usuario "
        f"exactamente esto: «¿A cuál {nombre.strip()}? ¿{lista}?»"
    )


def palabras_de(texto: str) -> list[str]:
    """Las palabras, sin tildes ni puntuación: «Ro, Club de lectura» → ro, club,
    de, lectura. Con `split()`, la coma quedaba pegada («ro,») y «Ro» no
    encontraba a nadie (28/09/2026)."""
    return re.findall(r"\w+", plano(texto))


def _parecida(buscada: str, agendada: str) -> bool:
    """«Gise» → «Gisela» (el comienzo); «Peres» → «Pérez» (un error de tipeo)."""
    if len(buscada) >= 2 and agendada.startswith(buscada):
        return True
    return len(buscada) >= 4 and SequenceMatcher(None, buscada, agendada).ratio() >= 0.8


def buscar_persona(personas: list[Persona], nombre: str, con: str = "mails") -> list[Persona]:
    """Por el nombre completo, por algunas de sus palabras en cualquier orden
    («Ro», «Gise del club de lectura») y, si así no hay nadie, por comienzos de
    palabra o con errores de tipeo. Entre las que tienen `con` («mails»,
    «telefonos»; vacío: cualquiera)."""
    utiles = [p for p in personas if getattr(p, con)] if con else list(personas)
    buscado = palabras_de(nombre)
    iguales = [p for p in utiles if palabras_de(p.nombre) == buscado]
    if iguales:
        return iguales
    # «el plomero», «mi mamá»: el artículo no es parte del nombre agendado.
    palabras = set(buscado) - _SUELTAS
    if not palabras:
        return []
    enteras = [p for p in utiles if palabras <= set(palabras_de(p.nombre))]
    if enteras:
        return enteras
    return [
        p for p in utiles
        if all(any(_parecida(b, a) for a in palabras_de(p.nombre)) for b in palabras)
    ]  # fmt: skip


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
    # Como se agenda en el celular: «011 15 2345-6789», «00 54 …».
    if digitos.startswith("00"):
        digitos = digitos[2:]
    elif digitos.startswith("0"):
        digitos = digitos[1:]
    if len(digitos) == 12 and not digitos.startswith("54"):
        # El «15» de los celulares va después del código de área (2 a 4 cifras).
        for largo in (2, 3, 4):
            if digitos[largo : largo + 2] == "15":
                digitos = digitos[:largo] + digitos[largo + 2 :]
                break
    if len(digitos) == 10:
        return "549" + digitos
    if len(digitos) == 12 and digitos.startswith("54") and not digitos.startswith("549"):
        return "549" + digitos[2:]
    return digitos


def telefono_para_guardar(telefono: str) -> str:
    """Con el código de país si se lo sabe («+5491123456789»); si no, como lo
    dijo (un número corto no es de otro país)."""
    numero = normalizar_telefono(telefono)
    return f"+{numero}" if len(numero) >= 11 else telefono.strip()


def telefono_dicho(telefono: str, pedido: str) -> bool:
    """¿Lo dijo el usuario? Como sea que lo haya escrito: «11 2345 6789»,
    «011 15 2345-6789» y «+54 9 11 2345-6789» son el mismo."""
    buscado = normalizar_telefono(telefono)
    return bool(buscado) and any(
        normalizar_telefono(trozo) == buscado
        for trozo in re.findall(r"\+?\d[\d\s().-]{4,}\d", pedido)
    )


def _resumen(persona: Persona) -> str:
    datos = [f"tel. {t}" for t in persona.telefonos] + list(persona.mails)
    return ", ".join(datos) or "sin teléfono ni mail"


_QUITAR_TELEFONOS = {"telefono", "telefonos", "numero", "numeros", "celular", "celu"}
_QUITAR_MAILS = {"mail", "mails", "gmail", "email", "correo", "correos"}


def _sin(valores: list[str], quitar: str, telefonos: bool) -> list[str] | None:
    """Sin el teléfono o el mail puntual que dijo; None si no lo tiene."""
    if telefonos:
        cifras = re.sub(r"\D", "", quitar)
        if len(cifras) < 4:
            return None
        final = cifras[-8:]
        quedan = [v for v in valores if not normalizar_telefono(v).endswith(final)]
    else:
        quedan = [v for v in valores if plano(v) != plano(quitar)]
    return quedan if len(quedan) < len(valores) else None


def herramientas_de_mensajes(
    abrir: Abrir,
    memoria: Memoria | None = None,
    correo: Correo | None = None,
    documentos: Callable[[], Path] = carpeta_de_documentos,
    reloj: Callable[[], datetime] = datetime.now,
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
                opciones = [f"{p.nombre} ({p.mails[0]})" for p in candidatos[:8]]
                return f"No mandé nada: {cual_de(para, opciones)}"
        return (
            f"No tengo el mail de {para}: no está en la agenda de Cece ni en los contactos de "
            "Google. Preguntale la dirección; si te la da, guardala con guardar_contacto."
        )

    def recordar_pedido(argumentos: dict[str, Any], dicho: str) -> dict[str, Any]:
        pedido[0] = dicho
        return argumentos

    def con_el_mail_dicho(argumentos: dict[str, Any], dicho: str) -> dict[str, Any]:
        """Para agendar y cambiar: si el usuario dijo una sola dirección y el
        modelo no la pasó, ésa."""
        pedido[0] = dicho
        direcciones = {d[0] for d in _DIRECCION.finditer(dicho)}
        if not str(argumentos.get("mail") or "").strip() and len(direcciones) == 1:
            argumentos = {**argumentos, "mail": direcciones.pop()}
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
        chat = (
            "en WhatsApp con el mensaje escrito. Todavía NO se mandó: falta que el usuario "
            "toque Enviar."
        )
        if encontrado is not None and encontrado.telefono:
            abrir(direccion_de_whatsapp(texto, encontrado.telefono))
            return f"Abrí el chat de {encontrado.nombre} {chat}"
        if contacto.strip():
            candidatos = buscar_persona(de_google(), contacto, "telefonos")
            numeros = {normalizar_telefono(p.telefonos[0]) for p in candidatos}
            if len(numeros) == 1:
                abrir(direccion_de_whatsapp(texto, numeros.pop()))
                return f"Abrí el chat de {candidatos[0].nombre} {chat}"
            if candidatos:
                opciones = [
                    f"{p.nombre} (termina en {normalizar_telefono(p.telefonos[0])[-4:]})"
                    for p in candidatos[:8]
                ]
                return f"No abrí nada: {cual_de(contacto, opciones)}"
        abrir(direccion_de_whatsapp(texto))
        donde = "en la agenda" if correo is None else "en la agenda ni en los contactos de Google"
        falta = (
            f" No tengo el número de {contacto} {donde}: si el usuario te lo dice, "
            "guardalo con guardar_contacto y la próxima vez se abre su chat directo."
            if contacto
            else ""
        )
        return (
            "Abrí WhatsApp con el mensaje escrito. Todavía NO se mandó: el usuario tiene "
            f"que elegir el contacto y tocar Enviar.{falta}"
        )

    def no_dicho(telefono: str, mail: str) -> str | None:
        """Un teléfono o un mail que el usuario no dijo no se guarda."""
        if telefono.strip() and not telefono_dicho(telefono, pedido[0]):
            return (
                f"No lo guardé: el usuario no dijo el número {telefono}. Nunca inventes "
                "datos: preguntale cuál es."
            )
        if mail.strip():
            if not _DIRECCION.fullmatch(mail.strip()):
                return f"«{mail}» no es una dirección de mail: preguntale cuál es."
            if not dicha_en(mail.strip(), pedido[0]):
                return (
                    f"No lo guardé: el usuario no dijo la dirección {mail}. Nunca inventes "
                    "datos: preguntale cuál es (que la escriba)."
                )
        return None

    def agendar_en_google(nombre: str, telefono: str, mail: str) -> str:
        assert correo is not None
        if (problema := no_dicho(telefono, mail)) is not None:
            return problema
        try:
            personas = correo.personas()
            iguales = [
                p for p in personas
                if p.recurso and palabras_de(p.nombre) == palabras_de(nombre)
            ]  # fmt: skip
            if iguales:
                ya = f"No agendé otro: {iguales[0].nombre} ya está en los contactos de Google"
                if not telefono.strip() and not mail.strip():
                    return f"{ya} ({_resumen(iguales[0])})."
                # qwen3:4b contaba que ya estaba y no seguía (28/09/2026): la
                # llamada, armada.
                dato = f'telefono="{telefono.strip()}"' if telefono.strip() else ""
                dato += (", " if dato else "") + (f'mail="{mail.strip()}"' if mail.strip() else "")
                return (
                    f"{ya} ({_resumen(iguales[0])}). Ahora llamá a modificar_contacto con "
                    f'nombre="{iguales[0].nombre}", {dato} (y sumar=true si el usuario '
                    "dijo que es otro, además del que tiene): el usuario ve el cambio y lo "
                    "confirma con la contraseña."
                )
            telefonos = (telefono_para_guardar(telefono),) if telefono.strip() else ()
            mails = (mail.strip(),) if mail.strip() else ()
            correo.agendar(" ".join(nombre.split()), telefonos, mails)
        except SinNube as error:
            return f"No lo agendé. {error}"
        datos = ", ".join([f"tel. {t}" for t in telefonos] + list(mails)) or "sólo el nombre"
        return f"Listo: agendé a {' '.join(nombre.split())} en los contactos de Google ({datos})."

    def guardar_contacto(nombre: str, telefono: str = "", mail: str = "") -> str:
        if not nombre.strip():
            return "Falta el nombre del contacto: preguntale al usuario."
        problema = correo.falta_edicion() if correo is not None else "sin Google"
        if problema is None:
            return agendar_en_google(nombre, telefono, mail)
        if memoria is None:
            return "No tengo dónde guardar contactos."
        numero = normalizar_telefono(telefono) if telefono else ""
        try:
            guardado = memoria.guardar_contacto(nombre, numero, mail.strip())
        except (SinMemoria, ValueError) as motivo:
            return f"No lo guardé. {motivo}"
        aviso = ""
        if correo is not None and correo.conectado():
            aviso = f" Quedó en la agenda de Cece, no en Google: {problema}"
        return f"Guardé a {guardado.nombre} en la agenda ({_datos(guardado)}).{aviso}"

    def ver_contactos() -> str:
        contactos = memoria.contactos() if memoria is not None else []
        if not contactos:
            return "La agenda está vacía."
        return "Agenda: " + "; ".join(f"{c.nombre} ({_datos(c)})" for c in contactos)

    def todos(de: str = "") -> list[Persona]:
        """Los de Google y los de la agenda de Cece (o los de uno solo), por nombre."""
        propios = [
            Persona(
                c.nombre, (c.mail,) if c.mail else (), (f"+{c.telefono}",) if c.telefono else ()
            )
            for c in (memoria.contactos() if memoria is not None else [])
        ]
        assert correo is not None
        gente = propios if de != "google" else []
        if de != "cece":
            gente = gente + correo.personas()
        return sorted(gente, key=lambda p: palabras_de(p.nombre))

    def listar_contactos(
        tienen: str = "", nombre: str = "", contar: bool = False, planilla: bool = False,
        de: str = "",
    ) -> str:  # fmt: skip
        filtro = _FILTROS.get(tienen.strip().casefold())
        if tienen.strip() and filtro is None:
            return f"«tienen» es uno de: {', '.join(_FILTROS)} (o vacío: todos)."
        de = plano(de.strip())
        if de not in ("", "cece", "google"):
            return "«de» es cece (sólo la agenda de Cece), google (sólo Google) o vacío: todos."
        try:
            gente = todos(de)
        except SinNube as error:
            return str(error)
        if filtro is not None:
            gente = [p for p in gente if filtro(p)]
        if nombre.strip():
            gente = buscar_persona(gente, nombre, "")
        cuales = " ".join(
            x for x in (_DICHO.get(tienen.strip().casefold(), ""),
                        f"con «{nombre.strip()}» en el nombre" if nombre.strip() else "") if x
        )  # fmt: skip
        donde = {"cece": "en la agenda de Cece", "google": "en Google"}.get(de, "")
        cuales = " ".join(x for x in ("contactos", donde, cuales) if x)
        if not gente:
            return f"No hay {cuales}."
        if contar:
            entre = "" if de else " (entre Google y la agenda de Cece)"
            return f"Hay {len(gente)} {cuales}{entre}."
        if len(gente) <= TOPE_EN_LA_CHARLA and not planilla:
            # qwen3:4b decía sólo los teléfonos de una lista de mails (3 de 3,
            # 28/09/2026): cada dato con su nombre, y que no se omita ninguno.
            return (
                f"{len(gente)} {cuales}:\n"
                + "\n".join(_fila_dicha(p) for p in gente)
                + "\nContáselos uno por uno con TODOS sus datos (mails y teléfonos), sin "
                "omitir ninguno."
            )
        ruta = _planilla(gente, documentos(), cuales, reloj())
        abrir(str(ruta))
        return (
            f"Hay {len(gente)} {cuales}. Son muchos para decirlos: los guardé en una "
            f"planilla ({ruta}, columnas Nombre, Mails y Teléfonos) y la abrí. Contale eso; "
            "no los enumeres."
        )

    def cuantos_del_pedido(argumentos: dict[str, Any], dicho: str) -> dict[str, Any]:
        """«¿Cuántos contactos…?» es contar; «una planilla / un archivo», planilla."""
        if re.search(r"\bcuant[oa]s\b", dicho) and not re.search(r"\b(lista|listado)", dicho):
            argumentos = {**argumentos, "contar": True}
        # La planilla, sólo si la pidió: qwen3:4b empezó a pasar planilla=true
        # en «hazme un listado de los mails» y no decía ninguno (3 de 3,
        # 29/09/2026). Si son muchos, igual va a una planilla.
        pide = bool(re.search(r"\b(planilla|archivo|excel|csv|hoja de calculo)\b", dicho))
        argumentos = {**argumentos, "planilla": pide}
        # «Los que tengo en la agenda de Cece»: sin esto, el modelo no tenía cómo
        # separarlos y pidió la terminal para leer la base de datos (29/09/2026).
        if not str(argumentos.get("de") or "").strip():
            if re.search(r"\bagenda de (cece|ce ce|vos)\b|\btu agenda\b", dicho):
                argumentos = {**argumentos, "de": "cece"}
            elif re.search(r"\b(solo|unicamente|nada mas)\b.*\b(de|en) google\b", dicho):
                argumentos = {**argumentos, "de": "google"}
        return argumentos

    def buscar_contacto(nombre: str) -> str:
        partes = []
        propio = de_la_agenda(nombre)
        if propio is not None:
            partes.append(f"{propio.nombre}, en la agenda de Cece: {_datos(propio)}")
        try:
            personas = correo.personas() if correo is not None else []
        except SinNube as error:
            personas = []
            if not partes:
                return str(error)
        for p in buscar_persona(personas, nombre, "")[:8]:
            datos = [f"tel. {t}" for t in p.telefonos] + list(p.mails)
            partes.append(f"{p.nombre}, en los contactos de Google: {', '.join(datos)}")
        if not partes:
            return (
                f"No encontré a «{nombre}» ni en la agenda de Cece ni en los contactos de Google."
            )
        return "; ".join(partes) + "."

    elegidos: dict[tuple[str, str], tuple[float, Persona | str]] = {}

    def de_google_para_editar(nombre: str, para: str) -> Persona | str:
        """El contacto de Google que se va a cambiar o borrar, o un texto que
        dice por qué no. Vale un rato: la contraseña se pide con él a la vista."""
        clave = (para, plano(nombre.strip()))
        guardado = elegidos.get(clave)
        if guardado and time.monotonic() - guardado[0] < _VIGENCIA_S:
            return guardado[1]
        resultado = _de_google_para_editar(nombre)
        if not isinstance(resultado, str):
            elegidos[clave] = (time.monotonic(), resultado)
        return resultado

    def _de_google_para_editar(nombre: str) -> Persona | str:
        if correo is None:
            return "Los contactos de Google no están disponibles."
        if (problema := correo.falta_edicion()) is not None:
            return problema
        if not nombre.strip():
            return "Falta a quién: preguntale al usuario."
        try:
            candidatos = buscar_persona(correo.personas(), nombre, "")
        except SinNube as error:
            return str(error)
        guardados = [p for p in candidatos if p.recurso]
        if len(guardados) == 1:
            return guardados[0]
        if guardados:
            opciones = [f"{p.nombre} ({_resumen(p)})" for p in guardados[:8]]
            lista = ", ".join(opciones[:-1]) + f" o {opciones[-1]}"
            # «Contestale… y nada más»: con una oferta («¿querés que…?»), el
            # agente la tomaba por una promesa sin acción (ver nube.py).
            return (
                f"No toqué nada: hay {len(guardados)} contactos que se llaman así. "
                f"Contestale al usuario exactamente esto y nada más: «¿A cuál "
                f"{nombre.strip()}? ¿{lista}?»"
            )
        if candidatos:
            return (
                f"«{candidatos[0].nombre}» es de los «otros contactos» de Google (alguien con "
                "quien se escribió), no un contacto guardado: Google no deja cambiarlo ni "
                "borrarlo. Se puede agendar con guardar_contacto."
            )
        return f"No encontré a «{nombre}» en los contactos de Google."

    Cambio = tuple[Persona, str | None, tuple[str, ...] | None, tuple[str, ...] | None]

    def cambio(
        nombre: str, nuevo_nombre: str, telefono: str, mail: str, sumar: bool, quitar: str
    ) -> Cambio | str:
        """(contacto, nombre nuevo, teléfonos, mails): None lo que no cambia."""
        persona = de_google_para_editar(nombre, "modificar")
        if isinstance(persona, str):
            return persona
        if (problema := no_dicho(telefono, mail)) is not None:
            return problema.replace("No lo guardé", "No cambié nada")
        nuevo = " ".join(nuevo_nombre.split())
        if nuevo and not set(palabras_de(nuevo)) <= set(palabras_de(pedido[0])):
            return (
                f"No cambié nada: el usuario no dijo el nombre «{nuevo}». Preguntale cómo "
                "quiere que quede."
            )
        telefonos, mails = list(persona.telefonos), list(persona.mails)
        que = plano(quitar.strip())
        if que and not re.search(r"\b(saca|borra|quita|elimina|sin)", pedido[0]):
            # qwen3:4b pasó quitar="mail" en «agregale otro mail» y le sacaba
            # el que tenía (28/09/2026): sacar, sólo si el usuario lo dijo.
            que = ""
        if que in _QUITAR_TELEFONOS:
            telefonos = []
        elif que in _QUITAR_MAILS:
            mails = []
        elif que:
            sin = _sin(mails, que, False) if "@" in que else _sin(telefonos, que, True)
            if sin is None:
                return (
                    f"{persona.nombre} no tiene «{quitar.strip()}» ({_resumen(persona)}): "
                    "preguntale al usuario cuál le saca."
                )
            if "@" in que:
                mails = sin
            else:
                telefonos = sin
        for valores, dato in ((telefonos, telefono_para_guardar(telefono) if telefono.strip()
                               else ""), (mails, mail.strip())):  # fmt: skip
            if not dato or plano(dato) in {plano(v) for v in valores}:
                continue
            if dato.startswith("+") and normalizar_telefono(dato) in {
                normalizar_telefono(v) for v in valores
            }:
                continue
            if sumar or que or not valores:
                valores.append(dato)
            else:
                valores[0] = dato  # el principal
        resultado: Cambio = (
            persona,
            nuevo if nuevo and nuevo != persona.nombre else None,
            tuple(telefonos) if tuple(telefonos) != persona.telefonos else None,
            tuple(mails) if tuple(mails) != persona.mails else None,
        )
        if resultado[1:] == (None, None, None):
            return (
                f"No hay nada que cambiarle a {persona.nombre} ({_resumen(persona)}): "
                "preguntale al usuario qué dato cambia y cómo queda."
            )
        return resultado

    def _cambios_dichos(c: Cambio) -> str:
        persona, nuevo, telefonos, mails = c
        partes = [f"el nombre, a «{nuevo}»"] if nuevo else []
        for antes, despues, que in (
            (persona.telefonos, telefonos, "teléfono"), (persona.mails, mails, "mail")
        ):  # fmt: skip
            if despues is not None:
                partes.append(
                    f"{que}: {', '.join(antes) or 'ninguno'} → {', '.join(despues) or 'ninguno'}"
                )
        return "; ".join(partes)

    def modificar_contacto(
        nombre: str, nuevo_nombre: str = "", telefono: str = "", mail: str = "",
        sumar: bool = False, quitar: str = "",
    ) -> str:  # fmt: skip
        c = cambio(nombre, nuevo_nombre, telefono, mail, bool(sumar), quitar)
        if isinstance(c, str):
            return c
        assert correo is not None
        try:
            correo.modificar(c[0].recurso, c[1], c[2], c[3])
        except SinNube as error:
            return f"No se cambió. {error}"
        elegidos.clear()
        return (
            f"Listo: le cambié a {c[0].nombre}, en los contactos de Google, {_cambios_dichos(c)}."
        )

    def comprobar_cambio(
        nombre: str, nuevo_nombre: str = "", telefono: str = "", mail: str = "",
        sumar: bool = False, quitar: str = "",
    ) -> str | None:  # fmt: skip
        c = cambio(nombre, nuevo_nombre, telefono, mail, bool(sumar), quitar)
        return c if isinstance(c, str) else None

    def describir_cambio(
        nombre: str, nuevo_nombre: str = "", telefono: str = "", mail: str = "",
        sumar: bool = False, quitar: str = "",
    ) -> str:  # fmt: skip
        c = cambio(nombre, nuevo_nombre, telefono, mail, bool(sumar), quitar)
        if isinstance(c, str):
            return f"Cambiar el contacto «{nombre}» de Google"
        return f"Cambiarle a {c[0].nombre}, en los contactos de Google, {_cambios_dichos(c)}"

    def que_cambia_del_pedido(argumentos: dict[str, Any], dicho: str) -> dict[str, Any]:
        """«Agregale otro número» suma; «sacale el mail» quita; el mail dicho,
        si el modelo no lo pasó (lo olvidaba al sumarlo, 28/09/2026)."""
        argumentos = con_el_mail_dicho(argumentos, dicho)
        if re.search(r"\b(agrega|suma)(le|me)? (otro|un|el|este|su)\b|\botro (numero|telefono|"
                     r"celu|celular|g?mail|correo|email)\b", dicho):  # fmt: skip
            argumentos = {**argumentos, "sumar": True}
        if not str(argumentos.get("quitar") or "").strip():
            sacar = re.search(
                r"\b(saca|borra|quita|elimina)(le)? (el|la|su|sus|los) "
                r"(numero|telefono|celu|celular|g?mail|correo|email)",
                dicho,
            )
            if sacar:
                es_mail = "mail" in sacar[4] or "correo" in sacar[4]
                argumentos = {**argumentos, "quitar": "mail" if es_mail else "telefono"}
        return argumentos

    Baja = tuple[Contacto | None, Persona | None]

    def baja(nombre: str, de: str) -> Baja | str:
        """(de la agenda de Cece, de Google): lo que se borra, o por qué no."""
        de = plano(de.strip()).replace(" ", "_")
        if de not in ("", "cece", "google", "los_dos"):
            return "«de» es cece, google o los_dos (o vacío)."
        propio = de_la_agenda(nombre) if de != "google" else None
        de_google_: Persona | None = None
        motivo = ""
        if correo is not None and de != "cece":
            encontrado = de_google_para_editar(nombre, "borrar")
            if isinstance(encontrado, str):
                motivo = encontrado
            else:
                de_google_ = encontrado
        if propio is not None and de_google_ is not None and de == "":
            return (
                f"No borré nada: {nombre.strip()} está en la agenda de Cece ({_datos(propio)}) "
                f"y en los contactos de Google ({_resumen(de_google_)}). Preguntale al usuario "
                "exactamente esto: «¿Lo borro de la agenda de Cece, de Google o de los dos?»"
            )
        if propio is None and de_google_ is None:
            if motivo and not motivo.startswith("No encontré"):
                return motivo
            donde = "en la agenda de Cece" if correo is None else (
                "ni en la agenda de Cece ni en los contactos de Google"
            )  # fmt: skip
            return f"No tengo a «{nombre.strip()}» {donde}."
        return propio, de_google_

    def _baja_dicha(b: Baja) -> str:
        propio, de_google_ = b
        partes = [f"de la agenda de Cece a {propio.nombre} ({_datos(propio)})"] if propio else []
        if de_google_ is not None:
            partes.append(
                f"de los contactos de Google a {de_google_.nombre} ({_resumen(de_google_)})"
            )
        return " y ".join(partes)

    def comprobar_borrado(nombre: str, de: str = "") -> str | None:
        b = baja(nombre, de)
        return b if isinstance(b, str) else None

    def describir_borrado(nombre: str, de: str = "") -> str:
        b = baja(nombre, de)
        return (
            f"Borrar a {nombre} de los contactos"
            if isinstance(b, str)
            else f"Borrar {_baja_dicha(b)}"
        )

    def borrar_contacto(nombre: str, de: str = "") -> str:
        b = baja(nombre, de)
        if isinstance(b, str):
            return b
        propio, de_google_ = b
        if de_google_ is not None:
            assert correo is not None
            try:
                correo.borrar(de_google_.recurso)
            except SinNube as error:
                return f"No se borró. {error}"
            elegidos.clear()
        if propio is not None and memoria is not None:
            memoria.borrar_contacto(propio.numero)
        return f"Listo: borré {_baja_dicha(b)}."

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
                "la agenda de Cece o en los contactos de Google; el usuario lo manda. Usala "
                "cuando pidan mandar un WhatsApp. Nunca digas que lo mandaste."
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
            )
            if correo is None
            else (
                "Agenda un contacto NUEVO en los contactos de Google del usuario: su nombre "
                "y su teléfono o su mail, tal como los dijo. Nunca inventes datos. Para "
                "cambiarle datos a uno que ya existe, modificar_contacto."
            ),
            parametros=(
                Parametro("nombre", "string", "El nombre del contacto."),
                Parametro("telefono", "string", "El teléfono, como lo dijo el usuario.", False),
                Parametro("mail", "string", "Su dirección de mail.", False),
            ),
            ejecutar=guardar_contacto,
            # Agenda uno nuevo: no pisa nada (si ya existe, lo dice).
            destructiva=False,
            internet=correo is not None,
            ajustar=con_el_mail_dicho,
            disparadores=(
                r"\b(guarda|agenda|anota)(me)? (el (numero|telefono|mail|correo) de|a )",
                r"\b(agrega|suma)(me)? a .*\b(a|en) (mis|los|tus) contactos\b",
            ),
            describir=lambda nombre, telefono="", mail="": (
                f"Agendar a {nombre}"
                + (" en los contactos de Google" if correo else " en la agenda")
            ),
        ),
        Herramienta(
            nombre="borrar_contacto",
            descripcion=(
                "Borra un contacto de la agenda de Cece. Requiere confirmación."
                if correo is None
                else "Borra un contacto: de los contactos de Google o de la agenda de Cece. "
                "Requiere confirmación."
            ),
            parametros=(Parametro("nombre", "string", "El nombre del contacto."),)
            + (
                ()
                if correo is None
                else (
                    Parametro(
                        "de",
                        "string",
                        "De dónde, sólo si el usuario lo dijo: cece, google o los_dos.",
                        False,
                    ),
                )  # fmt: skip
            ),
            ejecutar=borrar_contacto,
            destructiva=True,
            internet=correo is not None,
            describir=describir_borrado,
            comprobar=comprobar_borrado,
            disparadores=(
                r"\b(borra|elimina|saca|quita)(me)? (a .*\b(de|en) (mis|los|tus) contactos"
                r"|(el|al) contacto de)\b",
            ),
        ),
    ]
    if correo is None:
        resultado.append(
            Herramienta(
                nombre="ver_contactos",
                descripcion="Los contactos guardados en la agenda de Cece, con teléfono y mail.",
                ejecutar=ver_contactos,
                destructiva=False,
                describir=lambda: "Mirar la agenda",
            )
        )
    else:
        resultado.append(
            Herramienta(
                nombre="modificar_contacto",
                descripcion=(
                    "Cambia los datos de un contacto de Google que ya existe: el nombre, el "
                    "teléfono o el mail; sumarle otro o sacarle uno (confirma con la "
                    "contraseña). Los datos nuevos, tal como los dijo el usuario: nunca "
                    "inventes."
                ),
                parametros=(
                    Parametro(
                        "nombre",
                        "string",
                        "A quién, como está agendado («Lucía», «plomero», «mamá»).",
                    ),
                    Parametro("nuevo_nombre", "string", "El nombre nuevo, si lo cambia.", False),
                    Parametro("telefono", "string", "El teléfono nuevo, como lo dijo.", False),
                    Parametro("mail", "string", "El mail nuevo.", False),
                    Parametro(
                        "sumar",
                        "boolean",
                        "true si pide agregar otro sin sacar el que tiene.",
                        False,
                    ),
                    Parametro(
                        "quitar",
                        "string",
                        "Qué le saca: telefono, mail, o el número o mail puntual.",
                        False,
                    ),
                ),  # fmt: skip
                ejecutar=modificar_contacto,
                internet=True,
                comprobar=comprobar_cambio,
                describir=describir_cambio,
                ajustar=que_cambia_del_pedido,
                disparadores=(
                    r"\b(cambia|modifica|actualiza|corregi|edita|reemplaza)(le|me)? "
                    r"(el|la|los|su|sus) (numero|telefono|celu|celular|g?mail|correo|email"
                    r"|nombre)s? (a|de|del)\b",
                    r"\b(agrega|suma)le (otro|un|el|este|su) (numero|telefono|celu|celular|g?mail"
                    r"|correo|email)",
                    r"\b(saca|borra|quita|elimina)le (el|la|su|sus|los) (numero|telefono|celu"
                    r"|celular|g?mail|correo|email)",
                    r"\b(cambia|modifica|actualiza|edita)(me)? (el|al) contacto de\b",
                ),
            )
        )
        # Con Google, listar_contactos reemplaza a ver_contactos: con las dos,
        # el modelo miraba sólo la agenda de Cece y decía «no lo tenés».
        resultado.append(
            Herramienta(
                nombre="listar_contactos",
                descripcion=(
                    "Lista o cuenta los contactos del usuario (los de Google y la agenda "
                    "de Cece), con filtros: «listame los que tienen mail», «¿cuántos tienen "
                    "teléfono y no mail?», «los del club de lectura», «los que tengo en la "
                    "agenda de Cece» (de=cece). Si son muchos, arma una planilla y la abre. "
                    "Para una persona puntual, buscar_contacto."
                ),
                parametros=(
                    Parametro(
                        "tienen",
                        "string",
                        "Qué tienen que tener: mail, telefono, los_dos, mail_sin_telefono, "
                        "telefono_sin_mail (vacío: todos).",
                        False,
                    ),
                    Parametro("nombre", "string", "Palabras del nombre, si filtra por eso.", False),
                    Parametro("contar", "boolean", "true si sólo pregunta cuántos.", False),
                    Parametro("planilla", "boolean", "true si pide un archivo o planilla.", False),
                    Parametro(
                        "de",
                        "string",
                        "cece: sólo la agenda de Cece; google: sólo Google; vacío: todos.",
                        False,
                    ),
                ),  # fmt: skip
                ejecutar=listar_contactos,
                destructiva=False,  # crea un archivo nuevo, nunca pisa uno
                internet=True,
                ajustar=cuantos_del_pedido,
                describir=lambda tienen="", nombre="", contar=False, planilla=False, de="": (
                    "Contar los contactos" if contar else "Listar los contactos"
                ),
                disparadores=(
                    r"\b(lista(do|me)?|lista de|cuant[oa]s|todos (mis|los)) .*\bcontactos\b",
                    r"\bcontactos\b.*\b(que )?(tienen|con) (g?mail|correo|telefono|numero)",
                    r"\bcontactos\b.*\bque se llamen?\b",
                    r"\b(lista(do|me)?|lista de)\b.*\b(g?mails?|correos|telefonos|numeros)\b",
                    # «Agendá a Juan en la agenda de Cece» es guardar: «agenda»
                    # como verbo, no como sustantivo.
                    r"^(?!.*\b(guarda|agrega|anota|borra|saca|elimina)(le|me)?\b)"
                    r"(?!.*\bagenda(le|me)? a\b).*"
                    r"\bcontactos\b.*\b(agenda de (cece|ce ce|vos)|tu agenda)\b",
                    r"\b(agenda de (cece|ce ce)|tu agenda)\b.*\bcontactos\b",
                ),
            )
        )
        resultado.append(
            Herramienta(
                nombre="buscar_contacto",
                descripcion=(
                    "Busca a alguien por su nombre en todos los contactos del usuario (los "
                    "de Google y la agenda de Cece), con su teléfono y su mail: «¿cuál es "
                    "el número de Lucía?», «¿tengo a Juan en mis contactos?»."
                ),
                parametros=(Parametro("nombre", "string", "A quién, por su nombre."),),
                ejecutar=buscar_contacto,
                destructiva=False,
                internet=True,
                disparadores=(
                    r"\b(cual|cuales|pasame|decime|dame|tenes|busca(me)?) (es |son )?(el|los) "
                    r"(numero|telefono|celu|celular|g?mail|correo|email)s? de\b",
                    # «Guardá a Juan en mis contactos» es guardar_contacto; cambiarlo
                    # o borrarlo, las otras.
                    _NI_AGENDAR_NI_CAMBIAR + r".*\b(en|entre) (mis|los|tus) contactos\b",
                    _NI_AGENDAR_NI_CAMBIAR + r".*\bcontacto de\b",
                    # «contactos que se llamen…» es listar_contactos: insistir con
                    # ésta hacía buscar a cualquiera (28/09/2026).
                    r"\ba alguien que se llame",
                ),
            )
        )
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


def _fila_dicha(persona: Persona) -> str:
    datos = [f"mail: {', '.join(persona.mails)}"] if persona.mails else []
    datos += [f"teléfono: {', '.join(persona.telefonos)}"] if persona.telefonos else []
    return f"- {persona.nombre} — {'; '.join(datos)}"


def _planilla(gente: list[Persona], carpeta: Path, cuales: str, ahora: datetime) -> Path:
    """Un .csv nuevo en Documentos (se abre con la planilla de cálculo). Nunca
    pisa uno que exista."""
    carpeta.mkdir(parents=True, exist_ok=True)
    base = f"{cuales[0].upper()}{cuales[1:]} ({ahora:%d-%m-%Y %H.%M})".replace("/", "-")
    ruta = carpeta / f"{base}.csv"
    numero = 2
    while ruta.exists():
        ruta = carpeta / f"{base} ({numero}).csv"
        numero += 1
    with ruta.open("x", encoding="utf-8", newline="") as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow(("Nombre", "Mails", "Teléfonos"))
        for p in gente:
            escritor.writerow((p.nombre, "; ".join(p.mails), "; ".join(p.telefonos)))
    return ruta


def _datos(contacto: Contacto) -> str:
    datos = [f"+{contacto.telefono}" if contacto.telefono else "", contacto.mail]
    return ", ".join(d for d in datos if d) or "sin datos"
