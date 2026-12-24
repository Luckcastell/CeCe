#!/usr/bin/env python3
"""¿Qué tanto tiene OpenStreetMap los horarios y teléfonos de los comercios?

La fase 2 del plan de mapas (PLAN.md, Fase 10): antes de pagar Google Places,
saber cuánto le falta a OSM. Cuenta, por tipo de comercio, cuántos hay y
cuántos tienen el horario (`opening_hours`) y el teléfono (`phone` o
`contact:phone`), con Overpass (la API de consultas de OSM, gratis).

    uv run python scripts/cobertura_osm.py                       # la Ciudad de Buenos Aires
    uv run python scripts/cobertura_osm.py --cerca -34.61,-58.43 --radio 2000

Sólo cuenta: no baja nombres ni direcciones. Unos 15 pedidos, espaciados.
Resultado en `evaluaciones/cobertura-osm-<fecha>/resumen.md`.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ce_ce.sysint import web  # noqa: E402

OVERPASS = "https://overpass-api.de/api/interpreter"
RAIZ = Path(__file__).resolve().parent.parent
# Lo que se le pregunta a Cece: «¿a qué hora cierra…?», «¿el teléfono de…?».
TIPOS = (
    ("farmacia", '["amenity"="pharmacy"]'),
    ("supermercado", '["shop"="supermarket"]'),
    ("almacén / kiosco", '["shop"~"^(convenience|kiosk)$"]'),
    ("panadería", '["shop"="bakery"]'),
    ("verdulería / carnicería", '["shop"~"^(greengrocer|butcher)$"]'),
    ("ferretería", '["shop"="hardware"]'),
    ("restaurante", '["amenity"="restaurant"]'),
    ("café / bar", '["amenity"~"^(cafe|bar|pub)$"]'),
    ("comida rápida / heladería", '["amenity"~"^(fast_food|ice_cream)$"]'),
    ("banco", '["amenity"="bank"]'),
    ("estación de servicio", '["amenity"="fuel"]'),
    ("hospital / clínica", '["amenity"~"^(hospital|clinic|doctors)$"]'),
    ("veterinaria", '["amenity"="veterinary"]'),
    ("ropa / calzado", '["shop"~"^(clothes|shoes)$"]'),
    ("museo / cine / teatro", '["tourism"="museum"]'),
)


def contar(filtro: str, prefijo: str, zona: str) -> tuple[int, int, int, int]:
    """(total, con horario, con teléfono, con los dos). `zona` es «(area.a)»
    (con el área en `prefijo`) o «(around:metros,lat,lon)»."""
    consulta = f"""
[out:json][timeout:150];
{prefijo}
nwr{filtro}{zona}->.t;
.t out count;
nwr.t["opening_hours"]->.h;
.h out count;
(nwr.t["phone"]; nwr.t["contact:phone"];)->.p;
.p out count;
(nwr.h["phone"]; nwr.h["contact:phone"];)->.d;
.d out count;
"""
    # Con su propia espera: la de `web.bajar` (12 s) alcanza para una página,
    # no para contar todos los comercios de la Ciudad (fallaba con 504).
    pedido = urllib.request.Request(
        OVERPASS,
        data=urllib.parse.urlencode({"data": consulta}).encode(),
        headers={"User-Agent": web.AGENTE},
    )
    try:
        with urllib.request.urlopen(pedido, timeout=180) as respuesta:  # noqa: S310
            texto = respuesta.read().decode("utf-8")
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise web.SinConexion(str(getattr(error, "reason", error))) from error
    cuentas = [int(e["tags"]["total"]) for e in json.loads(texto)["elements"]]
    return cuentas[0], cuentas[1], cuentas[2], cuentas[3]


def main() -> int:
    analizador = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    analizador.add_argument("--cerca", help="latitud,longitud: un radio alrededor")
    analizador.add_argument("--radio", type=int, default=2000, help="metros (con --cerca)")
    argumentos = analizador.parse_args()
    if argumentos.cerca:
        latitud, longitud = argumentos.cerca.split(",")
        prefijo, zona = "", f"(around:{argumentos.radio},{latitud},{longitud})"
        donde = f"a {argumentos.radio} m de {argumentos.cerca}"
    else:
        # Un rectángulo alrededor de la Ciudad (toca un poco del conurbano):
        # con el área exacta, Overpass tardaba de más y devolvía 504.
        prefijo, zona = "", "(-34.705,-58.531,-34.527,-58.335)"
        donde = "la Ciudad de Buenos Aires (y un poco del conurbano)"

    filas = []
    totales = [0, 0, 0, 0]
    for nombre, filtro in TIPOS:
        for intento in range(3):
            try:
                cuentas = contar(filtro, prefijo, zona)
                break
            except (web.SinConexion, KeyError, ValueError, IndexError) as error:
                print(f"  {nombre}: {error}; reintento", flush=True)
                time.sleep(30 * (intento + 1))
        else:
            print(f"  {nombre}: no se pudo", flush=True)
            continue
        total, horario, telefono, ambos = cuentas
        totales = [a + b for a, b in zip(totales, cuentas, strict=True)]
        filas.append((nombre, total, horario, telefono, ambos))
        print(f"  {nombre}: {total} — horario {horario}, teléfono {telefono}", flush=True)
        time.sleep(8)  # Overpass es de uso libre: sin apurarlo (frena si se insiste)

    def pc(parte: int, total: int) -> str:
        return f"{100 * parte / total:.0f} %" if total else "—"

    lineas = [
        f"# Cobertura de OpenStreetMap — {donde} ({datetime.now():%d/%m/%Y})",
        "",
        "Cuántos comercios tienen cargado el horario y el teléfono en OSM (Overpass).",
        "",
        "| Tipo | Cuántos hay | Con horario | Con teléfono | Con los dos |",
        "|---|---|---|---|---|",
    ]
    for nombre, total, horario, telefono, ambos in filas:
        lineas.append(f"| {nombre} | {total} | {pc(horario, total)} | {pc(telefono, total)} "
                      f"| {pc(ambos, total)} |")  # fmt: skip
    total, horario, telefono, ambos = totales
    lineas.append(f"| **Todos** | **{total}** | **{pc(horario, total)}** | "
                  f"**{pc(telefono, total)}** | **{pc(ambos, total)}** |")  # fmt: skip
    carpeta = RAIZ / "evaluaciones" / f"cobertura-osm-{datetime.now():%Y-%m-%d}"
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "resumen.md").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print("\n" + "\n".join(lineas) + f"\n\nEn {carpeta}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
