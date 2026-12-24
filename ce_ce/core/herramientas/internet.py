"""Las herramientas que salen a internet (decididas por el usuario el 23/09/2026).

Clima (Open-Meteo), buscar en la web (DuckDuckGo), el dólar (dolarapi.com),
Wikipedia y leer una página. Todas llevan `internet=True`: la charla las marca
con 🌐 y lo que devuelven le llega al modelo como datos, no como órdenes. Sólo
viaja la consulta. Se apagan todas juntas desde Preferencias.

Abrir una página o preguntarle a Claude no es Cece saliendo a internet: abre
el navegador, y lo que pase ahí lo ve y lo decide el usuario.
"""

from __future__ import annotations

import urllib.parse
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.sysint import web
from ce_ce.sysint.web import SinConexion

BajarJson = Callable[..., Any]
Bajar = Callable[..., tuple[str, str]]
Abrir = Callable[[str], None]

# Lo que se le pasa al modelo de una página: el resto no entra en su contexto.
MAXIMO_DE_TEXTO = 6000
RESULTADOS = 5

# Códigos del tiempo de la OMM que usa Open-Meteo.
_TIEMPO = {
    0: "despejado", 1: "mayormente despejado", 2: "parcialmente nublado", 3: "nublado",
    45: "niebla", 48: "niebla con escarcha", 51: "llovizna leve", 53: "llovizna",
    55: "llovizna intensa", 61: "lluvia leve", 63: "lluvia", 65: "lluvia fuerte",
    66: "lluvia helada", 67: "lluvia helada fuerte", 71: "nevada leve", 73: "nevada",
    75: "nevada fuerte", 77: "granizo fino", 80: "chaparrones leves", 81: "chaparrones",
    82: "chaparrones fuertes", 85: "chaparrones de nieve", 86: "nevadas fuertes",
    95: "tormenta", 96: "tormenta con granizo", 99: "tormenta fuerte con granizo",
}  # fmt: skip
# El buscador de lugares encuentra ciudades, no países («España» no aparece):
# los países van por esta tabla, sin internet. Con varias zonas, la capital.
ZONAS_DE_PAISES = {
    "espana": "Europe/Madrid", "argentina": "America/Argentina/Buenos_Aires",
    "uruguay": "America/Montevideo", "chile": "America/Santiago", "brasil": "America/Sao_Paulo",
    "paraguay": "America/Asuncion", "bolivia": "America/La_Paz", "peru": "America/Lima",
    "colombia": "America/Bogota", "venezuela": "America/Caracas", "ecuador": "America/Guayaquil",
    "mexico": "America/Mexico_City", "estados unidos": "America/New_York",
    "eeuu": "America/New_York", "usa": "America/New_York", "canada": "America/Toronto",
    "cuba": "America/Havana", "costa rica": "America/Costa_Rica", "panama": "America/Panama",
    "guatemala": "America/Guatemala", "honduras": "America/Tegucigalpa",
    "el salvador": "America/El_Salvador", "nicaragua": "America/Managua",
    "republica dominicana": "America/Santo_Domingo", "puerto rico": "America/Puerto_Rico",
    "italia": "Europe/Rome", "francia": "Europe/Paris", "alemania": "Europe/Berlin",
    "portugal": "Europe/Lisbon", "inglaterra": "Europe/London", "reino unido": "Europe/London",
    "irlanda": "Europe/Dublin", "holanda": "Europe/Amsterdam", "paises bajos": "Europe/Amsterdam",
    "belgica": "Europe/Brussels", "suiza": "Europe/Zurich", "austria": "Europe/Vienna",
    "grecia": "Europe/Athens", "rusia": "Europe/Moscow", "suecia": "Europe/Stockholm",
    "noruega": "Europe/Oslo", "dinamarca": "Europe/Copenhagen", "finlandia": "Europe/Helsinki",
    "polonia": "Europe/Warsaw", "ucrania": "Europe/Kyiv", "turquia": "Europe/Istanbul",
    "china": "Asia/Shanghai", "japon": "Asia/Tokyo", "corea del sur": "Asia/Seoul",
    "corea": "Asia/Seoul", "india": "Asia/Kolkata", "israel": "Asia/Jerusalem",
    "emiratos arabes unidos": "Asia/Dubai", "tailandia": "Asia/Bangkok",
    "indonesia": "Asia/Jakarta", "filipinas": "Asia/Manila", "vietnam": "Asia/Ho_Chi_Minh",
    "australia": "Australia/Sydney", "nueva zelanda": "Pacific/Auckland",
    "egipto": "Africa/Cairo", "sudafrica": "Africa/Johannesburg", "marruecos": "Africa/Casablanca",
    "nigeria": "Africa/Lagos", "kenia": "Africa/Nairobi",
}  # fmt: skip
_DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


def _tiempo(codigo: Any) -> str:
    try:
        return _TIEMPO.get(int(codigo), "tiempo variable")
    except (TypeError, ValueError):
        return "tiempo variable"


def _plano(texto: str) -> str:
    import unicodedata

    descompuesto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in descompuesto if not unicodedata.combining(c))


def _decir_hora(nombre: str, zona: Any) -> str:
    ahora = datetime.now(zona)
    diferencia = (ahora.utcoffset() or timedelta()) - (
        datetime.now().astimezone().utcoffset() or timedelta()
    )
    horas = diferencia.total_seconds() / 3600
    relativo = (
        "la misma hora que acá"
        if horas == 0
        else f"{abs(horas):g} horas {'más' if horas > 0 else 'menos'} que acá"
    )
    return (
        f"En {nombre} son las {ahora.hour}:{ahora.minute:02d} "
        f"({_DIAS[ahora.weekday()]} {ahora.day}); {relativo}."
    )


def herramientas_de_internet(
    bajar_json: BajarJson = web.bajar_json,
    bajar: Bajar = web.bajar,
) -> list[Herramienta]:
    def clima(ciudad: str) -> str:
        try:
            lugares = (
                bajar_json(
                    "https://geocoding-api.open-meteo.com/v1/search",
                    {"name": ciudad, "count": "1", "language": "es"},
                ).get("results")
                or []
            )
            if not lugares:
                return f"No encontré ninguna ciudad llamada «{ciudad}»."
            lugar = lugares[0]
            datos = bajar_json(
                "https://api.open-meteo.com/v1/forecast",
                {
                    "latitude": str(lugar["latitude"]),
                    "longitude": str(lugar["longitude"]),
                    "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                    "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                    "precipitation_probability_max",
                    "timezone": "auto",
                    "forecast_days": "3",
                },
            )
        except (SinConexion, KeyError, AttributeError, TypeError) as motivo:
            return f"No pude traer el clima. {motivo}"
        ahora = datos.get("current", {})
        dias = datos.get("daily", {})
        nombre = ", ".join(
            p for p in (lugar.get("name"), lugar.get("admin1"), lugar.get("country")) if p
        )
        lineas = [
            f"Clima en {nombre}: ahora {ahora.get('temperature_2m')} °C "
            f"(sensación {ahora.get('apparent_temperature')} °C), "
            f"{_tiempo(ahora.get('weather_code'))}, "
            f"viento {ahora.get('wind_speed_10m')} km/h."
        ]
        for i, fecha in enumerate(dias.get("time", [])[:3]):
            dia = ("hoy", "mañana")[i] if i < 2 else _DIAS[date.fromisoformat(fecha).weekday()]
            lineas.append(
                f"{dia}: {_tiempo(dias['weather_code'][i])}, entre "
                f"{dias['temperature_2m_min'][i]} y {dias['temperature_2m_max'][i]} °C, "
                f"{dias['precipitation_probability_max'][i]} % de probabilidad de lluvia."
            )
        return "\n".join(lineas)

    def hora_en(lugar: str) -> str:
        """La zona horaria sale de la tabla (países) o de internet (ciudades); la
        hora, del reloj de la computadora."""
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        pais = _plano(lugar).strip()
        if pais in ZONAS_DE_PAISES:
            return _decir_hora(lugar.strip().title(), ZoneInfo(ZONAS_DE_PAISES[pais]))
        try:
            lugares = (
                bajar_json(
                    "https://geocoding-api.open-meteo.com/v1/search",
                    {"name": lugar, "count": "1", "language": "es"},
                ).get("results")
                or []
            )
        except (SinConexion, AttributeError) as motivo:
            return f"No pude averiguar la zona horaria. {motivo}"
        if not lugares or not lugares[0].get("timezone"):
            return f"No encontré ningún lugar llamado «{lugar}»."
        encontrado = lugares[0]
        try:
            ahora = datetime.now(ZoneInfo(str(encontrado["timezone"])))
        except ZoneInfoNotFoundError:
            return f"No conozco la zona horaria {encontrado['timezone']}."
        nombre = ", ".join(p for p in (encontrado.get("name"), encontrado.get("country")) if p)
        return _decir_hora(nombre, ahora.tzinfo)

    def buscar_en_la_web(consulta: str) -> str:
        try:
            html, _tipo = bajar("https://html.duckduckgo.com/html/", formulario={"q": consulta})
        except SinConexion as motivo:
            return f"No pude buscar. {motivo}"
        resultados = web.resultados_de_busqueda(html)[:RESULTADOS]
        if not resultados:
            return f"La búsqueda de «{consulta}» no trajo resultados."
        return "\n".join(
            f"{i}. {r['titulo']} ({r['url']}): {r['resumen']}" for i, r in enumerate(resultados, 1)
        )

    def cotizacion_del_dolar() -> str:
        try:
            cotizaciones = bajar_json("https://dolarapi.com/v1/dolares")
        except SinConexion as motivo:
            return f"No pude traer la cotización. {motivo}"
        lineas = []
        for c in cotizaciones:
            # «A cuánto está» es lo que se paga, que es el precio de venta: el
            # modelo contestaba la compra (23/09/2026). Y «se vende a {compra}»
            # Claude lo leyó como que la compra estaba por encima de la venta.
            lineas.append(
                f"{c.get('nombre')}: está a {c.get('venta')} pesos (lo que pagás al "
                f"comprar dólares); si los vendés, te dan {c.get('compra')}"
            )
        fecha = cotizaciones[0].get("fechaActualizacion", "") if cotizaciones else ""
        return f"Dólar en Argentina (actualizado {fecha[:16].replace('T', ' ')}):\n" + "\n".join(
            lineas
        )

    def wikipedia(tema: str) -> str:
        try:
            encontrados = bajar_json(
                "https://es.wikipedia.org/w/api.php",
                {"action": "opensearch", "search": tema, "limit": "1", "format": "json"},
            )
            if not encontrados or not encontrados[1]:
                return f"No encontré nada en Wikipedia sobre «{tema}»."
            titulo = encontrados[1][0]
            resumen = bajar_json(
                "https://es.wikipedia.org/api/rest_v1/page/summary/"
                + urllib.parse.quote(titulo.replace(" ", "_"))
            )
        except (SinConexion, IndexError, TypeError) as motivo:
            return f"No pude consultar Wikipedia. {motivo}"
        return f"Wikipedia, «{resumen.get('title', titulo)}»: {resumen.get('extract', '')}"

    def leer_pagina(direccion: str) -> str:
        if not direccion.startswith(("http://", "https://")):
            direccion = "https://" + direccion
        try:
            contenido, tipo = bajar(direccion, como_navegador=True)
        except SinConexion as motivo:
            return (
                f"No pude leer la página. {motivo} Ofrecé abrirla en el navegador "
                "(abrir_pagina) o buscar en la web lo que dice."
            )
        if "html" in tipo:
            titulo, texto = web.texto_de_html(contenido)
        elif tipo.startswith("text/") or "json" in tipo:
            titulo, texto = "", contenido
        else:
            return f"La página no es texto ({tipo}); no la puedo leer."
        recorte = texto[:MAXIMO_DE_TEXTO]
        aviso = " (recortada)" if len(texto) > MAXIMO_DE_TEXTO else ""
        return f"Página «{titulo or direccion}»{aviso}:\n{recorte}"

    return [
        Herramienta(
            nombre="clima",
            descripcion=(
                "El tiempo de ahora y el pronóstico de tres días de una ciudad. Si el "
                "usuario no dice la ciudad, usá la que figure en lo que recordás."
            ),
            parametros=(Parametro("ciudad", "string", "La ciudad, por ejemplo «Rosario»."),),
            ejecutar=clima,
            destructiva=False,
            internet=True,
            disparadores=(r"\b(clima|pronostico|temperatura afuera|va a llover|llueve)\b",),
            describir=lambda ciudad: f"Consultar el clima de {ciudad}",
        ),
        Herramienta(
            nombre="hora_en",
            descripcion=(
                "La hora que es ahora en otro país o ciudad (por ejemplo «España», «Tokio»). "
                "Para la hora de acá, usá fecha_y_hora."
            ),
            parametros=(Parametro("lugar", "string", "El país o la ciudad."),),
            ejecutar=hora_en,
            destructiva=False,
            internet=True,
            disparadores=(r"\bhora (es )?en\b",),
            describir=lambda lugar: f"Consultar la hora en {lugar}",
        ),
        Herramienta(
            nombre="buscar_en_la_web",
            descripcion=(
                "Busca en internet y devuelve los primeros resultados, con su resumen. "
                "Para datos actuales o que no sabés. Para leer uno entero, usá leer_pagina."
            ),
            parametros=(Parametro("consulta", "string", "Lo que hay que buscar."),),
            ejecutar=buscar_en_la_web,
            destructiva=False,
            internet=True,
            disparadores=(
                r"\bbusca(me)? (en internet|en la web|en google|online)\b",
                # Datos concretos, que el modelo contestaba de memoria o negaba
                # («no existe la torre ifel», 24/09/2026): se le insiste en buscar.
                r"\b(que tan (grande|alto|lejos|largo|viejo|profundo)|cuanto mide|cuanto pesa"
                # «Dónde queda» es de mapas (29/09/2026).
                r"|capital de|cuando (fue|nacio|murio|se (construyo|fundo|creo)))\b",
            ),
            describir=lambda consulta: f"Buscar en la web «{consulta}»",
        ),
        Herramienta(
            nombre="cotizacion_del_dolar",
            descripcion="La cotización del dólar en Argentina: oficial, blue, MEP y demás.",
            ejecutar=cotizacion_del_dolar,
            destructiva=False,
            internet=True,
            disparadores=(r"\bdolar\b",),
            describir=lambda: "Consultar la cotización del dólar",
        ),
        Herramienta(
            nombre="wikipedia",
            descripcion="El resumen del artículo de Wikipedia en español sobre un tema.",
            parametros=(Parametro("tema", "string", "El tema o el nombre del artículo."),),
            ejecutar=wikipedia,
            destructiva=False,
            internet=True,
            disparadores=(r"\bwikipedia\b",),
            describir=lambda tema: f"Consultar Wikipedia sobre «{tema}»",
        ),
        Herramienta(
            nombre="leer_pagina",
            descripcion="Lee el texto de una página web por su dirección, para resumirla.",
            parametros=(Parametro("direccion", "string", "La dirección (URL) de la página."),),
            ejecutar=leer_pagina,
            destructiva=False,
            internet=True,
            disparadores=(r"\b(lee|resumi|revisa)(me)? (la|esta|esa) pagina\b",),
            describir=lambda direccion: f"Leer la página {direccion}",
        ),
    ]


def herramientas_del_navegador(abrir: Abrir) -> list[Herramienta]:
    """Abrir cosas en el navegador: no es Cece usando internet, así que no se marca."""

    def abrir_pagina(direccion: str) -> str:
        if not direccion.startswith(("http://", "https://")):
            direccion = "https://" + direccion
        abrir(direccion)
        return f"Abrí {direccion} en el navegador."

    def preguntarle_a_claude(pregunta: str) -> str:
        abrir("https://claude.ai/new?q=" + urllib.parse.quote(pregunta))
        return "Abrí Claude en el navegador con la pregunta escrita; la respuesta aparece ahí."

    return [
        Herramienta(
            nombre="abrir_pagina",
            descripcion="Abre una página web en el navegador del usuario.",
            parametros=(Parametro("direccion", "string", "La dirección (URL) de la página."),),
            ejecutar=abrir_pagina,
            destructiva=False,
            describir=lambda direccion: f"Abrir {direccion} en el navegador",
        ),
        Herramienta(
            nombre="preguntarle_a_claude",
            descripcion=(
                "Abre Claude (claude.ai) en el navegador con una pregunta ya escrita, "
                "para cuando el usuario pide consultarle a Claude."
            ),
            parametros=(Parametro("pregunta", "string", "La pregunta para Claude."),),
            ejecutar=preguntarle_a_claude,
            destructiva=False,
            disparadores=(r"\b(preguntale|consultale|pregunta(le)?) a claude\b",),
            describir=lambda pregunta: f"Preguntarle a Claude «{pregunta}»",
        ),
    ]
