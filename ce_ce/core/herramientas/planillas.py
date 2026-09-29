"""Leer planillas (.ods, .xlsx, .csv) como texto, para `leer_archivo` (28/09/2026).

Sin esto, Cece pedía la terminal (`unzip -p … content.xml | sed …`) para
leer un .ods, con la contraseña de por medio. Un .ods y un .xlsx son un .zip
con XML adentro: alcanza con la biblioteca de Python, sin dependencias.

Cada hoja sale como filas con las celdas separadas por « | ». Las filas y
columnas vacías del final se recortan (una planilla tiene 1.048.576 filas
«repetidas» vacías, y el .ods las anota con un número).
"""

from __future__ import annotations

import csv
import re
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree

EXTENSIONES = (".ods", ".xlsx", ".csv")
# Un XML de más que esto dentro del .zip no se lee (un .zip puede ser una bomba).
MAXIMO_XML = 50 * 1024 * 1024
# Una celda repetida («number-columns-repeated») se repite hasta esto.
MAXIMO_REPETIDAS = 200

_ODS = {
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
}
_XLSX = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_RELACIONES = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
# Los formatos de fecha que Excel trae de fábrica (sin «numFmt» propio).
_FECHAS_DE_FABRICA = set(range(14, 23)) | {45, 46, 47}


class PlanillaIlegible(ValueError):
    pass


def es_planilla(camino: Path) -> bool:
    return camino.suffix.casefold() in EXTENSIONES


def leer_planilla(camino: Path) -> str:
    """El texto de todas las hojas. Lanza PlanillaIlegible si no se puede."""
    extension = camino.suffix.casefold()
    try:
        if extension == ".csv":
            hojas = [("", _filas_csv(camino))]
        elif extension == ".ods":
            hojas = _hojas_ods(camino)
        else:
            hojas = _hojas_xlsx(camino)
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError, UnicodeDecodeError) as error:
        raise PlanillaIlegible(
            f"{camino.name} no es una planilla que pueda leer ({error})."
        ) from error
    partes = []
    for nombre, filas in hojas:
        filas = _recortar(filas)
        if not filas:
            continue
        titulo = f"Hoja «{nombre}» ({len(filas)} filas):\n" if nombre else ""
        partes.append(titulo + "\n".join(" | ".join(fila) for fila in filas))
    return "\n\n".join(partes)


def _recortar(filas: list[list[str]]) -> list[list[str]]:
    """Sin las celdas vacías al final de cada fila ni las filas vacías del final."""
    limpias = []
    for fila in filas:
        while fila and not fila[-1].strip():
            fila = fila[:-1]
        limpias.append(fila)
    while limpias and not limpias[-1]:
        limpias.pop()
    return limpias


def _filas_csv(camino: Path) -> list[list[str]]:
    texto = camino.read_text(encoding="utf-8-sig")
    try:
        dialecto: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(texto[:4096], ",;\t")
    except csv.Error:
        dialecto = csv.excel
    return [list(fila) for fila in csv.reader(texto.splitlines(), dialecto)]


def _xml(archivo: zipfile.ZipFile, nombre: str) -> ElementTree.Element:
    if archivo.getinfo(nombre).file_size > MAXIMO_XML:
        raise PlanillaIlegible(f"la planilla es demasiado grande para leerla ({nombre}).")
    return ElementTree.fromstring(archivo.read(nombre))


def _hojas_ods(camino: Path) -> list[tuple[str, list[list[str]]]]:
    with zipfile.ZipFile(camino) as archivo:
        raiz = _xml(archivo, "content.xml")
    tabla, texto = f"{{{_ODS['table']}}}", f"{{{_ODS['text']}}}"
    hojas = []
    for hoja in raiz.iter(f"{tabla}table"):
        filas: list[list[str]] = []
        for fila in hoja.iter(f"{tabla}table-row"):
            celdas: list[str] = []
            for celda in fila:
                if celda.tag not in (f"{tabla}table-cell", f"{tabla}covered-table-cell"):
                    continue
                valor = "\n".join(
                    "".join(p.itertext()) for p in celda.iter(f"{texto}p")
                ).strip()  # fmt: skip
                veces = int(celda.get(f"{tabla}number-columns-repeated", "1"))
                celdas += [valor] * min(veces, MAXIMO_REPETIDAS)
            veces = int(fila.get(f"{tabla}number-rows-repeated", "1"))
            # Las filas vacías repetidas son el relleno hasta el final de la hoja.
            filas += [celdas] * (1 if not any(celdas) else min(veces, MAXIMO_REPETIDAS))
        hojas.append((hoja.get(f"{tabla}name", ""), filas))
    return hojas


def _hojas_xlsx(camino: Path) -> list[tuple[str, list[list[str]]]]:
    with zipfile.ZipFile(camino) as archivo:
        nombres = set(archivo.namelist())
        compartidos = []
        if "xl/sharedStrings.xml" in nombres:
            for item in _xml(archivo, "xl/sharedStrings.xml").iter(f"{_XLSX}si"):
                compartidos.append("".join(t.text or "" for t in item.iter(f"{_XLSX}t")))
        fechas = _estilos_de_fecha(archivo) if "xl/styles.xml" in nombres else set()
        libro = _xml(archivo, "xl/workbook.xml")
        relaciones = {
            r.get("Id"): r.get("Target", "") for r in _xml(archivo, "xl/_rels/workbook.xml.rels")
        }
        hojas = []
        for hoja in libro.iter(f"{_XLSX}sheet"):
            destino = relaciones.get(hoja.get(f"{_RELACIONES}id"), "")
            ruta = destino.lstrip("/") if destino.startswith("/") else f"xl/{destino}"
            if ruta not in nombres:
                continue
            filas = _filas_xlsx(_xml(archivo, ruta), compartidos, fechas)
            hojas.append((hoja.get("name", ""), filas))
    return hojas


def _estilos_de_fecha(archivo: zipfile.ZipFile) -> set[int]:
    """Los estilos de celda que son fechas: Excel guarda una fecha como un número
    (46293 es el 28/09/2026) y la muestra según el formato del estilo."""
    estilos = _xml(archivo, "xl/styles.xml")
    propios = {
        int(f.get("numFmtId", "0")): f.get("formatCode", "") for f in estilos.iter(f"{_XLSX}numFmt")
    }
    celdas = estilos.find(f"{_XLSX}cellXfs")
    fechas = set()
    for indice, estilo in enumerate(celdas if celdas is not None else []):
        formato = int(estilo.get("numFmtId", "0"))
        codigo = re.sub(r'"[^"]*"|\[[^]]*\]', "", propios.get(formato, "")).casefold()
        if formato in _FECHAS_DE_FABRICA or re.search(r"[dy]|mm?m", codigo):
            fechas.add(indice)
    return fechas


def _fecha(valor: str) -> str:
    try:
        momento = datetime(1899, 12, 30) + timedelta(days=float(valor))
    except (ValueError, OverflowError):
        return valor
    hora = f" {momento:%H:%M}" if momento.time() != datetime.min.time() else ""
    return f"{momento:%d/%m/%Y}{hora}"


def _filas_xlsx(
    hoja: ElementTree.Element,
    compartidos: list[str],
    fechas: set[int],
) -> list[list[str]]:
    filas: list[list[str]] = []
    for fila in hoja.iter(f"{_XLSX}row"):
        celdas: list[str] = []
        for celda in fila.iter(f"{_XLSX}c"):
            columna = _columna(celda.get("r", ""))
            if columna is not None and columna > len(celdas):
                celdas += [""] * min(columna - len(celdas), MAXIMO_REPETIDAS)
            tipo, valor = celda.get("t"), celda.find(f"{_XLSX}v")
            if tipo == "s" and valor is not None and valor.text is not None:
                indice = int(valor.text)
                celdas.append(compartidos[indice] if indice < len(compartidos) else "")
            elif tipo == "inlineStr":
                celdas.append("".join(t.text or "" for t in celda.iter(f"{_XLSX}t")))
            elif valor is not None and valor.text and int(celda.get("s", "0")) in fechas:
                celdas.append(_fecha(valor.text))
            else:
                celdas.append(valor.text or "" if valor is not None else "")
        numero = int(fila.get("r", len(filas) + 1))
        if numero - 1 > len(filas):  # filas vacías en el medio
            filas += [[] for _ in range(min(numero - 1 - len(filas), MAXIMO_REPETIDAS))]
        filas.append(celdas)
    return filas


def _columna(referencia: str) -> int | None:
    """«C7» → 2 (desde cero)."""
    letras = re.match(r"[A-Z]+", referencia)
    if not letras:
        return None
    numero = 0
    for letra in letras[0]:
        numero = numero * 26 + ord(letra) - ord("A") + 1
    return numero - 1
