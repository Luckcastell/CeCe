"""Las herramientas de la memoria y los recordatorios (Fase 6).

Decidido por el usuario (22/09/2026): recordar **no** pide contraseña, porque se
ve en la charla y no borra nada; olvidar y cancelar un recordatorio **sí**, como
todo lo que borra (PLAN.md §6). Lo que se va a olvidar o cancelar se describe
con el texto guardado, no con lo que diga el modelo: el modelo sólo da el
número.

Las horas las calcula el código, no el modelo: el modelo pasa «dentro de 30
minutos» o «a las 18:30», y lo demás (si es hoy o mañana, cuánto falta) sale
del reloj. Un modelo de 4B se equivoca sumando horas.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime, timedelta

from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.core.memoria import Memoria, MemoriaLlena, SinMemoria

Reloj = Callable[[], datetime]

# Más de una semana deja de ser un recordatorio y pasa a ser una agenda.
MINUTOS_MAXIMOS = 7 * 24 * 60
SEGUNDOS_MAXIMOS = MINUTOS_MAXIMOS * 60
_HORA = re.compile(r"^\s*(\d{1,2})(?:\s*[:.h]\s*(\d{2}))?\s*(?:hs?|horas?)?\s*$", re.IGNORECASE)
_DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


class HoraInvalida(ValueError):
    """No se entendió cuándo avisar. Lleva el mensaje para el modelo."""


def calcular_cuando(
    ahora: datetime,
    minutos: int | None = None,
    hora: str | None = None,
    para_manana: bool = False,
    *,
    segundos: int | None = None,
) -> datetime:
    """El momento del aviso, a partir de lo que pasó el modelo.

    Minutos y segundos se suman («en un minuto y medio»: 1 y 30). Los segundos
    los pidió el usuario el 23/09/2026: antes el mínimo era un minuto.
    """
    if minutos is not None or segundos is not None:
        total = (minutos or 0) * 60 + (segundos or 0)
        if not 1 <= total <= SEGUNDOS_MAXIMOS:
            raise HoraInvalida("El recordatorio tiene que ser entre un segundo y una semana.")
        return (ahora + timedelta(seconds=total)).replace(microsecond=0)
    if hora:
        encontrada = _HORA.match(hora)
        if encontrada is None:
            raise HoraInvalida(
                f"No entiendo la hora «{hora}»: pasala como HH:MM, por ejemplo 18:30."
            )
        horas, minutos_de_la_hora = int(encontrada[1]), int(encontrada[2] or 0)
        if horas > 23 or minutos_de_la_hora > 59:
            raise HoraInvalida(f"«{hora}» no es una hora del día.")
        cuando = ahora.replace(hour=horas, minute=minutos_de_la_hora, second=0, microsecond=0)
        # «Mañana», o una hora que hoy ya pasó: es la de mañana.
        if para_manana or cuando <= ahora:
            cuando += timedelta(days=1)
        return cuando
    raise HoraInvalida(
        "Falta cuándo avisar: pasá los minutos o segundos que faltan, o la hora (HH:MM)."
    )


def decir_cuando(cuando: datetime, ahora: datetime) -> str:
    """«hoy a las 18:30», «mañana a las 9:05», «el jueves 24 a las 9:00»."""
    hora = f"{cuando.hour}:{cuando.minute:02d}"
    dias = (cuando.date() - ahora.date()).days
    if dias == 0:
        return f"hoy a las {hora}"
    if dias == 1:
        return f"mañana a las {hora}"
    return f"el {_DIAS[cuando.weekday()]} {cuando.day} a las {hora}"


def decir_cuanto_falta(cuando: datetime, ahora: datetime) -> str:
    """«dentro de 30 segundos», «dentro de 2 minutos»; más de una hora, la hora."""
    faltan = round((cuando - ahora).total_seconds())
    if faltan < 60:
        return f"dentro de {faltan} segundo{'s' if faltan != 1 else ''}"
    if faltan < 3600:
        minutos, segundos = divmod(faltan, 60)
        texto = f"dentro de {minutos} minuto{'s' if minutos != 1 else ''}"
        return texto + (f" y {segundos} segundos" if segundos else "")
    return decir_cuando(cuando, ahora)


def herramientas_de_memoria(memoria: Memoria, reloj: Reloj = datetime.now) -> list[Herramienta]:
    # --- Recordar y olvidar ---------------------------------------------------------

    def recordar(dato: str) -> str:
        try:
            recuerdo = memoria.recordar(dato)
        except (MemoriaLlena, SinMemoria, ValueError) as motivo:
            return f"No lo guardé. {motivo}"
        return f"Guardado como el dato {recuerdo.numero}: {recuerdo.texto}"

    def comprobar_olvido(numero: int) -> str | None:
        if memoria.recuerdo(numero) is None:
            return f"No hay ningún dato con el número {numero}; no se borró nada."
        return None

    def describir_olvido(numero: int) -> str:
        recuerdo = memoria.recuerdo(numero)
        texto = recuerdo.texto if recuerdo is not None else f"el dato {numero}"
        return f"Olvidar «{texto}»"

    def olvidar(numero: int) -> str:
        recuerdo = memoria.recuerdo(numero)
        if recuerdo is None or not memoria.olvidar(numero):
            return f"No hay ningún dato con el número {numero}; no se borró nada."
        return f"Olvidé «{recuerdo.texto}»."

    # --- Recordatorios --------------------------------------------------------------

    def cuando_de(
        minutos: int | None, segundos: int | None, hora: str | None, para_manana: bool | None
    ) -> datetime:
        return calcular_cuando(reloj(), minutos, hora, bool(para_manana), segundos=segundos)

    def crear_recordatorio(
        texto: str,
        minutos: int | None = None,
        segundos: int | None = None,
        hora: str | None = None,
        para_manana: bool | None = None,
    ) -> str:
        try:
            cuando = cuando_de(minutos, segundos, hora, para_manana)
            recordatorio = memoria.agendar(texto, cuando)
        except (HoraInvalida, SinMemoria, ValueError) as motivo:
            return f"No lo agendé. {motivo}"
        return (
            f"Listo: te aviso «{recordatorio.texto}» {decir_cuanto_falta(cuando, reloj())} "
            f"(recordatorio {recordatorio.numero})."
        )

    def describir_recordatorio(
        texto: str,
        minutos: int | None = None,
        segundos: int | None = None,
        hora: str | None = None,
        para_manana: bool | None = None,
    ) -> str:
        try:
            cuando = decir_cuanto_falta(cuando_de(minutos, segundos, hora, para_manana), reloj())
        except HoraInvalida:
            cuando = "(sin hora clara)"
        return f"Recordarte «{texto}» {cuando}"

    def ver_recordatorios() -> str:
        pendientes = memoria.pendientes()
        if not pendientes:
            return "No hay recordatorios pendientes."
        ahora = reloj()
        lineas = [f"{r.numero}: {r.texto}, {decir_cuando(r.cuando, ahora)}" for r in pendientes]
        return "Recordatorios pendientes (número: qué, cuándo):\n" + "\n".join(lineas)

    def comprobar_cancelacion(numero: int) -> str | None:
        if memoria.recordatorio(numero) is None:
            return f"No hay ningún recordatorio pendiente con el número {numero}."
        return None

    def describir_cancelacion(numero: int) -> str:
        recordatorio = memoria.recordatorio(numero)
        if recordatorio is None:
            return f"Cancelar el recordatorio {numero}"
        cuando = decir_cuando(recordatorio.cuando, reloj())
        return f"Cancelar el recordatorio «{recordatorio.texto}» de {cuando}"

    def cancelar_recordatorio(numero: int) -> str:
        recordatorio = memoria.recordatorio(numero)
        if recordatorio is None or not memoria.cancelar(numero):
            return f"No hay ningún recordatorio pendiente con el número {numero}."
        return f"Cancelé el recordatorio «{recordatorio.texto}»."

    return [
        Herramienta(
            nombre="recordar",
            descripcion=(
                "Guarda para siempre un dato que el usuario te pide que recuerdes, para "
                "todas las charlas (por ejemplo «acordate de que mi hermana se llama Ana»). "
                "Usala sólo cuando te lo pidan. Escribí el dato en una frase que se entienda "
                "sola, por ejemplo «La hermana del usuario se llama Ana»."
            ),
            parametros=(Parametro("dato", "string", "El dato a recordar, en una frase."),),
            ejecutar=recordar,
            destructiva=False,
            disparadores=(
                r"\bacordate\b",
                r"\brecorda (que|esto)\b",
                r"\bno te olvides (de )?que\b",
                r"\banota(te)? que\b",
            ),
            describir=lambda dato: f"Recordar «{dato}»",
        ),
        Herramienta(
            nombre="olvidar",
            descripcion=(
                "Borra uno de los datos que recordás, por su número (el que figura en la "
                "lista de lo que recordás). Requiere que el usuario lo confirme."
            ),
            parametros=(Parametro("numero", "integer", "El número del dato a olvidar."),),
            ejecutar=olvidar,
            destructiva=True,
            disparadores=(r"\bolvida(te)?\b",),
            describir=describir_olvido,
            comprobar=comprobar_olvido,
        ),
        Herramienta(
            nombre="crear_recordatorio",
            # «Le avisa… con una notificación» hacía que, con un pedido imposible
            # («mandale un mail a Juan»), el modelo preguntara por el cliente de
            # correo en vez de decir que no puede: 0/5 contra 4/4 así redactada
            # (REGISTRO.md, 22/09/2026, noche).
            descripcion=(
                "Sólo cuando el usuario pide que le recuerdes o le avises algo más tarde. "
                "Nunca en lugar de hacer algo que se puede hacer ya (cerrar una aplicación, "
                "mandar un mensaje): para eso están sus herramientas. "
                "Programa un recordatorio: a la hora indicada, se lo decís al usuario en voz "
                "alta en esta computadora. Pasá cuánto falta en minutos (30 para «en media "
                "hora», 120 para «en dos horas») y/o segundos (30 para «en 30 segundos»), o "
                "la hora como HH:MM (por ejemplo «18:30»); con la hora, para_manana en true "
                "si es para mañana."
            ),
            parametros=(
                Parametro("texto", "string", "De qué hay que avisarle, en pocas palabras."),
                Parametro("minutos", "integer", "Dentro de cuántos minutos avisar.", False),
                Parametro("segundos", "integer", "Dentro de cuántos segundos avisar.", False),
                Parametro("hora", "string", "A qué hora avisar, como HH:MM.", False),
                Parametro("para_manana", "boolean", "Si la hora es de mañana.", False),
            ),
            ejecutar=crear_recordatorio,
            destructiva=False,
            disparadores=(
                r"\brecordame\b",
                r"\bavisame (en|a las|dentro|manana)\b",
            ),
            describir=describir_recordatorio,
        ),
        Herramienta(
            nombre="ver_recordatorios",
            descripcion="Lista los recordatorios pendientes, con su número y cuándo suenan.",
            ejecutar=ver_recordatorios,
            destructiva=False,
            describir=lambda: "Mirar los recordatorios pendientes",
        ),
        Herramienta(
            nombre="cancelar_recordatorio",
            descripcion=(
                "Cancela un recordatorio pendiente por su número (si no lo sabés, primero "
                "usá ver_recordatorios). Requiere que el usuario lo confirme."
            ),
            parametros=(Parametro("numero", "integer", "El número del recordatorio."),),
            ejecutar=cancelar_recordatorio,
            destructiva=True,
            disparadores=(r"\bcancela(me)? (el|la|ese|esa)? ?(recordatorio|aviso)\b",),
            describir=describir_cancelacion,
            comprobar=comprobar_cancelacion,
        ),
    ]
