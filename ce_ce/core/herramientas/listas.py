"""Listas: la de compras, la de pendientes, la que el usuario quiera.

Agregar y quitar un elemento no piden contraseña (decidido el 23/09/2026: sólo
lo irreversible o peligroso la pide); borrar una lista entera sí.
"""

from __future__ import annotations

from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.core.memoria import Memoria, SinMemoria


def _elementos(texto: str) -> list[str]:
    """«leche, pan y huevos» → tres elementos."""
    partes = texto.replace(" y ", ",").replace(";", ",").replace("\n", ",").split(",")
    return [p.strip() for p in partes if p.strip()]


def herramientas_de_listas(memoria: Memoria) -> list[Herramienta]:
    def agregar(lista: str, elementos: str) -> str:
        try:
            nuevos = memoria.agregar_a_lista(lista, _elementos(elementos))
        except SinMemoria as motivo:
            return f"No lo anoté. {motivo}"
        if not nuevos:
            return f"Ya estaba todo en la lista «{lista}»."
        return f"Agregué a la lista «{lista}»: {', '.join(nuevos)}."

    def ver(lista: str = "") -> str:
        if lista:
            elementos = memoria.lista(lista)
            if not elementos:
                return f"La lista «{lista}» está vacía o no existe."
            return f"Lista «{lista}»: " + ", ".join(elementos) + "."
        todas = memoria.listas()
        if not todas:
            return "No hay ninguna lista."
        return "Listas: " + ", ".join(f"{n} ({c})" for n, c in todas.items()) + "."

    def quitar(lista: str, elemento: str) -> str:
        quitado = memoria.quitar_de_lista(lista, elemento)
        if quitado is None:
            return f"«{elemento}» no estaba en la lista «{lista}»."
        return f"Saqué «{quitado}» de la lista «{lista}»."

    def comprobar_borrado(lista: str) -> str | None:
        return None if memoria.lista(lista) else f"La lista «{lista}» no existe o está vacía."

    def borrar(lista: str) -> str:
        cuantos = memoria.borrar_lista(lista)
        return f"Borré la lista «{lista}» ({cuantos} cosas)."

    return [
        Herramienta(
            nombre="agregar_a_lista",
            descripcion=(
                "Agrega cosas a una lista con nombre (compras, pendientes, la que sea). "
                "Varias cosas van separadas por comas."
            ),
            parametros=(
                Parametro("lista", "string", "El nombre de la lista, por ejemplo «compras»."),
                Parametro("elementos", "string", "Lo que hay que agregar, separado por comas."),
            ),
            ejecutar=agregar,
            destructiva=False,
            disparadores=(r"\b(agrega|anota|suma|pone)(le|me)?\b.*\blista\b",),
            describir=lambda lista, elementos: f"Agregar a la lista «{lista}»: {elementos}",
        ),
        Herramienta(
            nombre="ver_lista",
            descripcion=(
                "Dice qué hay en una lista. Sin nombre, dice qué listas hay y cuántas "
                "cosas tiene cada una."
            ),
            parametros=(Parametro("lista", "string", "El nombre de la lista.", False),),
            ejecutar=ver,
            destructiva=False,
            describir=lambda lista="": f"Mirar la lista «{lista}»" if lista else "Mirar las listas",
        ),
        Herramienta(
            nombre="quitar_de_lista",
            descripcion="Saca una cosa de una lista (por ejemplo, algo que ya se compró).",
            parametros=(
                Parametro("lista", "string", "El nombre de la lista."),
                Parametro("elemento", "string", "Lo que hay que sacar, tal como está anotado."),
            ),
            ejecutar=quitar,
            destructiva=False,
            describir=lambda lista, elemento: f"Sacar «{elemento}» de la lista «{lista}»",
        ),
        Herramienta(
            nombre="borrar_lista",
            descripcion="Borra una lista entera. Requiere que el usuario lo confirme.",
            parametros=(Parametro("lista", "string", "El nombre de la lista a borrar."),),
            ejecutar=borrar,
            destructiva=True,
            describir=lambda lista: (
                f"Borrar la lista «{lista}» entera ({len(memoria.lista(lista))} cosas)"
            ),
            comprobar=comprobar_borrado,
        ),
    ]
