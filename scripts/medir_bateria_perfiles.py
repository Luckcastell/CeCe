#!/usr/bin/env python3
"""Las mediciones de batería completas, en cada perfil de energía.

Junta lo de `medir_bateria.py` y `medir_bateria_resto.py` y lo corre una vez
por perfil —ahorro de energía, equilibrado y alto rendimiento—, cambiándolo
con `powerprofilesctl` (no pide contraseña) y volviendo al que estaba al
terminar, aunque se corte. Al final escribe una tabla que compara los tres.

    uv run python scripts/medir_bateria_perfiles.py
    uv run python scripts/medir_bateria_perfiles.py --perfiles balanced,performance
    uv run python scripts/medir_bateria_perfiles.py --sin-claude

Cada perfil lleva ~20 minutos (una hora las tres) y gasta ~10 % de batería:
conviene empezar con más del 70 %; si baja del 20 %, se corta. Mismas
condiciones que los otros dos: desenchufada, pantalla desbloqueada (no se
apaga mientras mide), sin usar la computadora y en silencio. **Suena** la voz
por los parlantes un par de minutos por perfil, y Claude gasta un poco del
plan en cada perfil (~2 % de las 5 horas), salvo con `--sin-claude`.

Resultados: `evaluaciones/bateria-<fecha>/` (un JSON por perfil y `resumen.md`).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import medir_bateria as mb  # noqa: E402
import medir_bateria_resto as resto  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
PERFILES = ("power-saver", "balanced", "performance")
NOMBRES = {"power-saver": "Ahorro", "balanced": "Equilibrado", "performance": "Rendimiento"}
# Lo que tarda la máquina en acomodarse a un perfil nuevo.
ASENTAR_S = 30
BATERIA_MINIMA = 20


def cambiar_perfil(perfil: str) -> bool:
    subprocess.run(["powerprofilesctl", "set", perfil], capture_output=True, timeout=10)
    return mb.perfil() == perfil


def bateria() -> int:
    return int((mb.BATERIA / "capacity").read_text())


def medir_perfil(perfil: str, sin_claude: bool, probar: bool = False) -> list[dict[str, Any]]:
    print(f"\n=== {NOMBRES.get(perfil, perfil)} ({perfil}), batería {bateria()} % ===", flush=True)
    resultados = mb.escenarios()
    solo = {"whisper", "parlantes", "eco", "internet", "google", "ventana", "claude"}
    if sin_claude or probar:
        solo.discard("claude")
    if probar:
        solo -= {"parlantes", "eco"}  # sin sonido
    resultados += resto.escenarios(solo)
    return resultados


def resumen(todos: dict[str, list[dict[str, Any]]], carpeta: Path) -> str:
    """Una fila por medición y una columna por perfil: watts por encima del
    reposo de ese perfil, y lo que tarda cada cosa."""
    reposos = {}
    for perfil, filas in todos.items():
        valores = [r["watts"] for r in filas
                   if r["nombre"].startswith("reposo") and r["watts"] is not None]  # fmt: skip
        reposos[perfil] = sum(valores) / len(valores) if valores else 0.0
    nombres: list[str] = []
    for filas in todos.values():
        for r in filas:
            if not r["nombre"].startswith("reposo") and r["nombre"] not in nombres:
                nombres.append(r["nombre"])
    perfiles = list(todos)
    lineas = [
        f"# Batería de Ce.Ce por perfil de energía — {carpeta.name}",
        "",
        "Watts por encima del reposo de cada perfil (y el total entre paréntesis); "
        "abajo de cada uno, cuánto tarda. Batería de "
        f"{mb.BATERIA_WH:.0f} Wh. Una tanda de ~40-80 s por medición: ±0,5 W de ruido.",
        "",
        "| Medición | " + " | ".join(NOMBRES.get(p, p) for p in perfiles) + " |",
        "|---" * (len(perfiles) + 1) + "|",
        "| **Reposo** | "
        + " | ".join(f"**{_n(reposos[p])} W** (~{_n(mb.BATERIA_WH / reposos[p])} h)"
                     if reposos[p] else "sin lecturas" for p in perfiles) + " |",
    ]  # fmt: skip
    for nombre in nombres:
        celdas = []
        for p in perfiles:
            fila = next((r for r in todos[p] if r["nombre"] == nombre), None)
            if fila is None:
                celdas.append("—")
                continue
            if fila["watts"] is None or not reposos[p]:
                celdas.append("sin lecturas")
                continue
            celda = f"{_n(fila['watts'] - reposos[p], '+.1f')} W ({_n(fila['watts'])})"
            if (extra := _tarda(fila)) is not None:
                celda += f"<br>{extra}"
            if fila.get("ojo"):
                celda += "<br>⚠ " + str(fila["ojo"])
            celdas.append(celda)
        lineas.append(f"| {nombre} | " + " | ".join(celdas) + " |")
    return "\n".join(lineas) + "\n"


def _n(numero: float, formato: str = ".1f") -> str:
    """Con coma decimal, como se escribe acá."""
    return format(numero, formato).replace(".", ",")


def _tarda(fila: dict[str, Any]) -> str | None:
    if fila.get("tokens_por_s"):
        por_respuesta = fila["segundos"] / max(1, fila["respuestas"])
        return f"{_n(fila['tokens_por_s'])} tokens/s, ~{por_respuesta:.0f} s por respuesta"
    if fila.get("segundos_por_respuesta"):
        return f"{_n(fila['segundos_por_respuesta'])} s por respuesta"
    if fila.get("carga_s"):
        return f"carga en {_n(fila['carga_s'])} s"
    if fila.get("segundos_de_audio"):
        return f"{_n(fila['segundos_de_audio'] / fila['segundos'])} × más rápido que el habla"
    if fila.get("frases") and "whisper" in fila["nombre"]:
        return f"{_n(fila['segundos'] / fila['frases'])} s por frase"
    return None


def main() -> int:
    analizador = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    analizador.add_argument("--perfiles", default=",".join(PERFILES))
    analizador.add_argument("--sin-claude", action="store_true", help="no gastar del plan")
    # Para probar el script (enchufada, los watts no valen): tiempos cortos,
    # sin sonido ni Claude, y el resultado en una carpeta temporal.
    analizador.add_argument("--probar", action="store_true", help=argparse.SUPPRESS)
    argumentos = analizador.parse_args()
    perfiles = [p.strip() for p in argumentos.perfiles.split(",") if p.strip()]
    global ASENTAR_S, BATERIA_MINIMA
    if argumentos.probar:
        medir_de_verdad = mb.medir
        mb.medir = lambda n, s, t: medir_de_verdad(n, min(s, 4), t)  # type: ignore[assignment]
        mb.a_bateria = lambda: True  # type: ignore[assignment]
        ASENTAR_S, BATERIA_MINIMA = 2, 0
    elif (problema := mb.listo_para_medir()) is not None:
        print(problema)
        return 1
    else:
        mb.sin_apagar_la_pantalla()
    if bateria() < 70:
        print(f"Aviso: hay {bateria()} % de batería y las tres tandas gastan ~30 %.", flush=True)

    carpeta = RAIZ / "evaluaciones" / f"bateria-{datetime.now():%Y-%m-%d-%H%M}"
    if argumentos.probar:
        import tempfile

        carpeta = Path(tempfile.mkdtemp(prefix="ce-ce-perfiles-")) / carpeta.name
    carpeta.mkdir(parents=True, exist_ok=True)
    original = mb.perfil()
    todos: dict[str, list[dict[str, Any]]] = {}
    try:
        for perfil in perfiles:
            if bateria() < BATERIA_MINIMA:
                print(f"Quedan {bateria()} % de batería: corto acá.", flush=True)
                break
            if not mb.a_bateria():
                print("La enchufaron: corto acá (enchufada no se puede medir).", flush=True)
                break
            if not cambiar_perfil(perfil):
                print(f"No se pudo pasar a {perfil}; lo salteo.", flush=True)
                continue
            time.sleep(ASENTAR_S)
            todos[perfil] = medir_perfil(perfil, argumentos.sin_claude, argumentos.probar)
            (carpeta / f"{perfil}.json").write_text(
                json.dumps(todos[perfil], ensure_ascii=False, indent=1), encoding="utf-8"
            )
            # La tabla, después de cada perfil: si se corta, queda lo medido.
            (carpeta / "resumen.md").write_text(resumen(todos, carpeta), encoding="utf-8")
    finally:
        cambiar_perfil(original)
        print(f"\nPerfil de vuelta en {original}.", flush=True)
    if todos:
        print(f"\n{resumen(todos, carpeta)}\nEn {carpeta}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
