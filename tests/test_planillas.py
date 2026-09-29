"""Leer planillas (.ods, .xlsx, .csv) con leer_archivo (28/09/2026): antes, Cece
pedía la terminal (`unzip -p … content.xml | sed …`) para leer un .ods."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from ce_ce.core.herramientas import sistema
from ce_ce.core.herramientas.planillas import PlanillaIlegible, leer_planilla

ODS = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content
  xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
  xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
  xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">
 <office:body><office:spreadsheet>
  <table:table table:name="Contactos">
   <table:table-row>
    <table:table-cell><text:p>Nombre</text:p></table:table-cell>
    <table:table-cell><text:p>Mails</text:p></table:table-cell>
    <table:table-cell><text:p>Teléfonos</text:p></table:table-cell>
   </table:table-row>
   <table:table-row>
    <table:table-cell><text:p>Lucía Pérez</text:p></table:table-cell>
    <table:table-cell><text:p>lucia@example.com</text:p></table:table-cell>
    <table:table-cell table:number-columns-repeated="1020"/>
   </table:table-row>
   <table:table-row>
    <table:table-cell table:number-columns-repeated="2"><text:p>Ana</text:p></table:table-cell>
    <table:table-cell><text:p>+54 9 11 <text:span>2345</text:span>-6789</text:p></table:table-cell>
   </table:table-row>
   <table:table-row table:number-rows-repeated="1048573">
    <table:table-cell table:number-columns-repeated="1024"/>
   </table:table-row>
  </table:table>
  <table:table table:name="Vacía">
   <table:table-row><table:table-cell/></table:table-row>
  </table:table>
 </office:spreadsheet></office:body>
</office:document-content>"""

XLSX = {
    "xl/workbook.xml": """<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
      xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
      <sheets><sheet name="Gastos" sheetId="1" r:id="rId1"/></sheets></workbook>""",
    "xl/_rels/workbook.xml.rels": """<Relationships
      xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
      <Relationship Id="rId1" Target="worksheets/sheet1.xml"
        Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/>
      </Relationships>""",
    "xl/sharedStrings.xml": """<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
      <si><t>Qué</t></si><si><t>Cuánto</t></si><si><r><t>Sú</t></r><r><t>per</t></r></si></sst>""",
    "xl/worksheets/sheet1.xml": """<worksheet
      xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>
      <row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>
      <row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>5000</v></c></row>
      <row r="4"><c r="A4" t="inlineStr"><is><t>Luz</t></is></c><c r="C4"><v>1.5</v></c></row>
      </sheetData></worksheet>""",
}


def test_un_ods_hoja_por_hoja(tmp_path: Path) -> None:
    ruta = tmp_path / "Contactos con mails.ods"
    with zipfile.ZipFile(ruta, "w") as archivo:
        archivo.writestr("content.xml", ODS)
    assert leer_planilla(ruta) == (
        "Hoja «Contactos» (3 filas):\n"
        "Nombre | Mails | Teléfonos\n"
        "Lucía Pérez | lucia@example.com\n"  # sin las 1020 celdas vacías
        "Ana | Ana | +54 9 11 2345-6789"  # sin el millón de filas vacías
    )


def test_un_xlsx(tmp_path: Path) -> None:
    ruta = tmp_path / "gastos.xlsx"
    with zipfile.ZipFile(ruta, "w") as archivo:
        for nombre, contenido in XLSX.items():
            archivo.writestr(nombre, contenido)
    assert leer_planilla(ruta) == (
        "Hoja «Gastos» (4 filas):\nQué | Cuánto\nSúper | 5000\n\nLuz |  | 1.5"
    )


def test_un_csv_con_punto_y_coma(tmp_path: Path) -> None:
    ruta = tmp_path / "gastos.csv"
    ruta.write_text("﻿Qué;Cuánto\nSúper;5000\n", encoding="utf-8")
    assert leer_planilla(ruta) == "Qué | Cuánto\nSúper | 5000"


def test_una_planilla_rota_se_explica(tmp_path: Path) -> None:
    ruta = tmp_path / "rota.ods"
    ruta.write_bytes(b"no es un zip")
    with pytest.raises(PlanillaIlegible, match="rota.ods no es una planilla"):
        leer_planilla(ruta)


def test_leer_archivo_lee_planillas(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    ruta = tmp_path / "Documentos" / "Contactos con mails.ods"
    ruta.parent.mkdir()
    with zipfile.ZipFile(ruta, "w") as archivo:
        archivo.writestr("content.xml", ODS)
    resultado = sistema.LEER_ARCHIVO.ejecutar(ruta="Documentos/Contactos con mails.ods")
    assert "Lucía Pérez | lucia@example.com" in resultado
    (tmp_path / "rota.xlsx").write_bytes(b"x")
    assert "no es una planilla" in sistema.LEER_ARCHIVO.ejecutar(ruta="rota.xlsx")


def test_leer_solo_lo_que_interesa_y_avisar_si_se_corta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Como el `grep '@'` que Cece pedía en la terminal (28/09/2026)."""
    monkeypatch.setenv("HOME", str(tmp_path))
    ruta = tmp_path / "Contactos con mails.ods"
    with zipfile.ZipFile(ruta, "w") as archivo:
        archivo.writestr("content.xml", ODS)
    solo = sistema.LEER_ARCHIVO.ejecutar(ruta="Contactos con mails.ods", contiene="@")
    assert "(sólo las 1 líneas con «@», de 4)" in solo
    assert "Hoja «Contactos»" in solo and "Lucía Pérez | lucia@example.com" in solo
    assert "Ana |" not in solo
    assert "Ninguna línea" in sistema.LEER_ARCHIVO.ejecutar(ruta="Contactos con mails.ods",
                                                           contiene="zzz")  # fmt: skip
    # Largo: se corta y lo dice, con cuántas líneas faltan.
    largo = tmp_path / "largo.txt"
    largo.write_text("\n".join(f"línea {n}" for n in range(3000)), encoding="utf-8")
    cortado = sistema.LEER_ARCHIVO.ejecutar(ruta="largo.txt")
    assert "CORTADO" in cortado and "usá «contiene»" in cortado
    assert "línea 2999" not in cortado
    assert sistema.LEER_ARCHIVO.ejecutar(ruta="largo.txt", contiene="línea 2999").endswith(
        "línea 2999"
    )


def test_las_fechas_de_un_xlsx(tmp_path: Path) -> None:
    """Excel guarda una fecha como un número (46293): se lee con el estilo."""
    ruta = tmp_path / "fechas.xlsx"
    estilos = """<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
      <numFmts><numFmt numFmtId="164" formatCode="DD/MM/YY"/>
               <numFmt numFmtId="165" formatCode="#,##0.00&quot; días&quot;"/></numFmts>
      <cellXfs><xf numFmtId="0"/><xf numFmtId="164"/><xf numFmtId="14"/><xf numFmtId="165"/>
      </cellXfs></styleSheet>"""
    hoja = """<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
      <sheetData><row r="1"><c r="A1" s="1"><v>46293</v></c><c r="B1" s="2"><v>46296.5</v></c>
      <c r="C1" s="3"><v>12</v></c><c r="D1"><v>46293</v></c></row></sheetData></worksheet>"""
    with zipfile.ZipFile(ruta, "w") as archivo:
        archivo.writestr("xl/workbook.xml", XLSX["xl/workbook.xml"])
        archivo.writestr("xl/_rels/workbook.xml.rels", XLSX["xl/_rels/workbook.xml.rels"])
        archivo.writestr("xl/styles.xml", estilos)
        archivo.writestr("xl/worksheets/sheet1.xml", hoja)
    # Una fecha propia y una de fábrica; «días» entre comillas no es una fecha.
    assert leer_planilla(ruta).endswith("28/09/2026 | 01/10/2026 12:00 | 12 | 46293")
