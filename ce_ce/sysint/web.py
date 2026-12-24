"""Pedidos a internet, para las herramientas que el usuario habilitó (23/09/2026).

Sólo viaja la consulta —la ciudad, lo que se busca, la dirección— y nunca la
charla. Con la biblioteca estándar: nada de dependencias para esto.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from typing import Any

from ce_ce import VERSION

log = logging.getLogger(__name__)

ESPERA_S = 12
# Tope de lo que se baja: una página enorme no entra en el contexto del modelo.
MAXIMO_BYTES = 2_000_000
# Con el enlace al proyecto: las reglas de uso de Nominatim (OpenStreetMap)
# piden que la aplicación se pueda identificar.
AGENTE = f"Ce.Ce/{VERSION} (asistente personal local; https://github.com/Luckcastell/CeCe)"
# Muchas páginas (ArtStation, detrás de Cloudflare) rechazan con 403 a lo que no
# parece un navegador (24/09/2026). Para leer páginas se presenta como uno; los
# servicios con API (clima, dólar, Wikipedia) siguen con el nombre de Ce.Ce.
NAVEGADOR = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/140.0.0.0 Safari/537.36"
)


class SinConexion(Exception):
    """No se pudo llegar. Lleva un mensaje para el modelo."""


def bajar(
    url: str,
    parametros: dict[str, str] | None = None,
    formulario: dict[str, str] | None = None,
    como_navegador: bool = False,
) -> tuple[str, str]:
    """(contenido, tipo) de una dirección http o https.

    Con `formulario`, se manda por POST (la búsqueda de DuckDuckGo lo pide: por
    GET devuelve su página de inicio, sin resultados).
    """
    if parametros:
        url = f"{url}?{urllib.parse.urlencode(parametros)}"
    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        raise SinConexion("Sólo abro direcciones http o https.")
    cuerpo = urllib.parse.urlencode(formulario).encode() if formulario else None
    cabeceras = {"User-Agent": AGENTE, "Accept-Language": "es-AR,es;q=0.9"}
    if como_navegador:
        cabeceras |= {
            "User-Agent": NAVEGADOR,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
    pedido = urllib.request.Request(url, data=cuerpo, headers=cabeceras)
    try:
        with urllib.request.urlopen(pedido, timeout=ESPERA_S) as respuesta:  # noqa: S310
            crudo = respuesta.read(MAXIMO_BYTES)
            tipo = str(respuesta.headers.get("Content-Type", ""))
            juego = respuesta.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as error:
        if error.headers.get("cf-mitigated") == "challenge" or (
            error.code == 403 and "cloudflare" in str(error.headers.get("server", "")).lower()
        ):
            # Exige ejecutar JavaScript en un navegador de verdad, a propósito
            # para frenar programas: no corresponde saltearlo (24/09/2026).
            raise SinConexion(
                "La página tiene una protección contra programas (Cloudflare) y sólo se "
                "deja ver desde un navegador."
            ) from error
        raise SinConexion(f"La página respondió con un error ({error.code}).") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise SinConexion(f"No pude conectarme ({getattr(error, 'reason', error)}).") from error
    return crudo.decode(juego, errors="replace"), tipo


def bajar_json(url: str, parametros: dict[str, str] | None = None) -> Any:
    texto, _tipo = bajar(url, parametros)
    try:
        return json.loads(texto)
    except ValueError as error:
        raise SinConexion("La respuesta no se entendió.") from error


class _Texto(HTMLParser):
    """El texto legible de una página, sin scripts, estilos ni menús."""

    _IGNORAR = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form"}
    _BLOQUES = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "tr", "section", "article"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.partes: list[str] = []
        self.titulo = ""
        self._ignorando = 0
        self._en_titulo = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._IGNORAR:
            self._ignorando += 1
        elif tag == "title":
            self._en_titulo = True
        elif tag in self._BLOQUES:
            self.partes.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._IGNORAR and self._ignorando:
            self._ignorando -= 1
        elif tag == "title":
            self._en_titulo = False

    def handle_data(self, data: str) -> None:
        if self._en_titulo:
            self.titulo += data
        elif not self._ignorando:
            self.partes.append(data)


def texto_de_html(html: str) -> tuple[str, str]:
    """(título, texto) de una página."""
    lector = _Texto()
    lector.feed(html)
    lineas = (" ".join(linea.split()) for linea in "".join(lector.partes).splitlines())
    return " ".join(lector.titulo.split()), "\n".join(linea for linea in lineas if linea)


class _Resultados(HTMLParser):
    """Los resultados de la versión HTML de DuckDuckGo."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.resultados: list[dict[str, str]] = []
        self._campo = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        clases = dict(attrs).get("class") or ""
        if tag == "a" and "result__a" in clases:
            self.resultados.append(
                {"titulo": "", "url": dict(attrs).get("href") or "", "resumen": ""}
            )
            self._campo = "titulo"
        elif "result__snippet" in clases and self.resultados:
            self._campo = "resumen"

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self._campo = ""

    def handle_data(self, data: str) -> None:
        if self._campo and self.resultados:
            self.resultados[-1][self._campo] += data


def resultados_de_busqueda(html: str) -> list[dict[str, str]]:
    lector = _Resultados()
    lector.feed(html)
    limpios = []
    for resultado in lector.resultados:
        url = resultado["url"]
        # DuckDuckGo pasa los enlaces por su redirección: se saca la dirección real.
        destino = urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get("uddg")
        if destino:
            url = destino[0]
        limpios.append(
            {
                "titulo": " ".join(resultado["titulo"].split()),
                "url": url,
                "resumen": " ".join(resultado["resumen"].split()),
            }
        )
    return [r for r in limpios if r["titulo"] and r["url"].startswith("http")]
