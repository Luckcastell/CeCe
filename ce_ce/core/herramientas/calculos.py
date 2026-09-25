"""Cuentas exactas y fechas: lo que un modelo de 4B hace «a ojo» y se equivoca.

`calcular` evalúa una expresión recorriendo su árbol, con una lista cerrada de
operaciones: nunca `eval`, que ejecutaría cualquier cosa que escriba el modelo.
"""

from __future__ import annotations

import ast
import math
import operator
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta

from ce_ce.core.herramientas.base import Herramienta, Parametro

_DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_MESES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)  # fmt: skip

_OPERACIONES: dict[type, Callable[..., float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}
_FUNCIONES: dict[str, Callable[..., float]] = {
    "raiz": math.sqrt,
    "sqrt": math.sqrt,
    "abs": abs,
    "redondear": round,
    "round": round,
    "log": math.log,
    "ln": math.log,
    "log10": math.log10,
    "sen": math.sin,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
}
_CONSTANTES = {"pi": math.pi, "e": math.e}
# Una potencia gigante colgaría la CPU: 10**10**10.
_EXPONENTE_MAXIMO = 1000


class CuentaInvalida(ValueError):
    pass


def evaluar(expresion: str) -> float:
    """El resultado de una cuenta. Acepta «15 % de 2000», «2,5 × 3» y «3^2»."""
    texto = expresion.strip().replace("×", "*").replace("÷", "/").replace("^", "**")
    # «15 % de 2000» o «15% of 2000»: porcentaje de algo.
    texto = re.sub(r"(\d+(?:[.,]\d+)?)\s*%\s*(?:de|of)\s*", r"(\1/100)*", texto)
    texto = re.sub(r"(\d),(\d)", r"\1.\2", texto)  # coma decimal
    try:
        arbol = ast.parse(texto, mode="eval")
    except SyntaxError as error:
        raise CuentaInvalida(f"No entiendo la cuenta «{expresion}».") from error
    return float(_nodo(arbol.body))


def _nodo(nodo: ast.AST) -> float:
    if isinstance(nodo, ast.Constant) and isinstance(nodo.value, int | float):
        return nodo.value
    if isinstance(nodo, ast.Name) and nodo.id in _CONSTANTES:
        return _CONSTANTES[nodo.id]
    if isinstance(nodo, ast.BinOp) and type(nodo.op) in _OPERACIONES:
        izquierda, derecha = _nodo(nodo.left), _nodo(nodo.right)
        if isinstance(nodo.op, ast.Pow) and abs(derecha) > _EXPONENTE_MAXIMO:
            raise CuentaInvalida("El exponente es demasiado grande.")
        try:
            return _OPERACIONES[type(nodo.op)](izquierda, derecha)
        except ZeroDivisionError as error:
            raise CuentaInvalida("No se puede dividir por cero.") from error
    if isinstance(nodo, ast.UnaryOp) and type(nodo.op) in _OPERACIONES:
        return _OPERACIONES[type(nodo.op)](_nodo(nodo.operand))
    if (
        isinstance(nodo, ast.Call)
        and isinstance(nodo.func, ast.Name)
        and nodo.func.id in _FUNCIONES
        and not nodo.keywords
    ):
        try:
            return float(_FUNCIONES[nodo.func.id](*(_nodo(a) for a in nodo.args)))
        except (ValueError, TypeError) as error:
            raise CuentaInvalida(f"No se puede calcular {nodo.func.id}: {error}") from error
    raise CuentaInvalida("La cuenta tiene algo que no sé calcular.")


def _numero(valor: float) -> str:
    """Como se dice: sin «.0» y con coma decimal."""
    if valor == int(valor) and abs(valor) < 1e15:
        return f"{int(valor):,}".replace(",", ".")
    return f"{valor:,.6g}".replace(",", " ").replace(".", ",").replace(" ", ".")


def calcular(expresion: str) -> str:
    try:
        return f"{expresion} = {_numero(evaluar(expresion))}"
    except CuentaInvalida as motivo:
        return str(motivo)


def leer_fecha(texto: str, hoy: date) -> date:
    """«2026-12-25», «25/12/2026», «25/12» (este año), «hoy», «mañana»."""
    plano = texto.strip().casefold()
    if plano in ("hoy", ""):
        return hoy
    if plano in ("mañana", "manana"):
        return hoy + timedelta(days=1)
    for formato in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(plano, formato).date()
        except ValueError:
            pass
    encontrada = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})", plano)
    if encontrada:
        # Sin año, la próxima vez que cae: «¿cuánto falta para Navidad?».
        fecha = date(hoy.year, int(encontrada[2]), int(encontrada[1]))
        return fecha if fecha >= hoy else fecha.replace(year=hoy.year + 1)
    raise CuentaInvalida(f"No entiendo la fecha «{texto}»: pasala como DD/MM/AAAA.")


def _decir(fecha: date) -> str:
    return f"{_DIAS[fecha.weekday()]} {fecha.day} de {_MESES[fecha.month - 1]} de {fecha.year}"


def herramientas_de_calculo(hoy: Callable[[], date] = date.today) -> list[Herramienta]:
    def calcular_fecha(fecha: str = "hoy", dias: int | None = None) -> str:
        try:
            base = leer_fecha(fecha, hoy())
        except (CuentaInvalida, ValueError) as motivo:
            return str(motivo)
        if dias:
            destino = base + timedelta(days=dias)
            return f"{dias} días después del {_decir(base)} es el {_decir(destino)}."
        faltan = (base - hoy()).days
        if faltan == 0:
            cuando = "Es hoy"
        elif faltan > 0:
            cuando = f"Faltan {faltan} días"
        else:
            cuando = f"Pasaron {-faltan} días"
        return f"El {_decir(base)}. {cuando}."

    return [
        Herramienta(
            nombre="calcular",
            descripcion=(
                "Hace una cuenta matemática exacta (no abre la aplicación Calculadora): "
                "sumas, restas, multiplicaciones, divisiones, "
                "potencias, porcentajes («15 % de 2000»), raíces (raiz(2)). Usala siempre "
                "que haya que calcular algo, en vez de hacerlo de memoria."
            ),
            parametros=(Parametro("expresion", "string", "La cuenta, con números y signos."),),
            ejecutar=calcular,
            destructiva=False,
            disparadores=(r"\bcuanto (es|da|son)\b", r"\bcalcula(me)?\b"),
            describir=lambda expresion: f"Calcular {expresion}",
        ),
        Herramienta(
            nombre="calcular_fecha",
            descripcion=(
                "Cuentas con fechas: qué día de la semana cae una fecha, cuántos días "
                "faltan o pasaron, o qué fecha es dentro de tantos días. Fecha como "
                "DD/MM (la próxima vez que cae), DD/MM/AAAA, «hoy» o «mañana». No "
                "inventes el año: si el usuario no lo dijo, pasá sólo día y mes."
            ),
            parametros=(
                Parametro("fecha", "string", "La fecha (DD/MM, DD/MM/AAAA, hoy, mañana).", False),
                Parametro("dias", "integer", "Días a sumar (negativo para restar).", False),
            ),
            ejecutar=calcular_fecha,
            destructiva=False,
            disparadores=(r"\bcuantos dias (faltan|pasaron|hay)\b", r"\bque dia (cae|es el)\b"),
            describir=lambda fecha="hoy", dias=None: f"Calcular la fecha ({fecha})",
        ),
    ]
