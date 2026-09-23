"""«Avisame cuando termine»: un programa que está corriendo o una descarga (Fase 6).

No es destructiva: sólo mira `/proc` y la carpeta de descargas. Lo que se mira
se arma acá, en código, con lo que se encontró al pedirlo: el modelo nombra el
programa, no los procesos.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Callable
from pathlib import Path

from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.core.vigilancia import Vigilancias
from ce_ce.sysint import procesos

_DESCARGAS = ("descarga", "bajando", "bajarse", "baje", "download")


def _plano(texto: str) -> str:
    descompuesto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in descompuesto if not unicodedata.combining(c))


def herramientas_de_vigilancia(
    vigilancias: Vigilancias,
    buscar: Callable[[str], list[procesos.Proceso]] = procesos.buscar,
    existe: Callable[[int], bool] = procesos.existe,
    descargas: Callable[[], list[str]] = procesos.descargas_a_medias,
    carpeta: Callable[[], Path] = procesos.carpeta_de_descargas,
) -> list[Herramienta]:
    def avisar_cuando_termine(que: str) -> str:
        if any(palabra in _plano(que) for palabra in _DESCARGAS):
            bajando = descargas()
            if not bajando:
                return f"No hay ninguna descarga en curso en {carpeta()}."
            nombres = ", ".join(bajando)
            vigilancias.agregar(
                f"la descarga de {nombres}",
                lambda: bool(set(descargas()) & set(bajando)),
            )
            return f"Te aviso cuando termine de bajarse {nombres}."
        encontrados = buscar(que)
        if not encontrados:
            return (
                f"No encontré ningún programa «{que}» corriendo. Hace falta el nombre del "
                "programa, por ejemplo «apt» o «firefox»."
            )
        pids = [p.pid for p in encontrados]
        nombre = encontrados[0].nombre
        vigilancias.agregar(nombre, lambda: any(existe(pid) for pid in pids))
        cuantos = "un proceso" if len(pids) == 1 else f"{len(pids)} procesos"
        return f"Te aviso cuando termine {nombre} ({cuantos})."

    return [
        Herramienta(
            nombre="avisar_cuando_termine",
            descripcion=(
                "Le avisa al usuario cuando termina un programa que está corriendo (pasá "
                "su nombre, por ejemplo «apt» o «ffmpeg») o cuando terminan las descargas "
                "del navegador (pasá «descarga»)."
            ),
            parametros=(Parametro("que", "string", "El nombre del programa, o «descarga»."),),
            ejecutar=avisar_cuando_termine,
            destructiva=False,
            disparadores=(r"\bavisame cuando (se )?(termine|acabe|baje)\b",),
            describir=lambda que: f"Avisarte cuando termine «{que}»",
        )
    ]
