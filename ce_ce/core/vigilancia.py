"""Lo que Cece está esperando que termine, para avisar (Fase 6).

Sólo en memoria, a propósito: un proceso no sobrevive a apagar la
computadora, así que tampoco tiene sentido que su vigilancia lo haga. El reloj
de los avisos (`ui/avisos.py`) pregunta cada tanto cuáles terminaron.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Vigilancia:
    numero: int
    descripcion: str
    sigue: Callable[[], bool]


class Vigilancias:
    def __init__(self) -> None:
        self._candado = threading.Lock()
        self._activas: list[Vigilancia] = []
        self._proximo = 1

    def agregar(self, descripcion: str, sigue: Callable[[], bool]) -> Vigilancia:
        with self._candado:
            vigilancia = Vigilancia(self._proximo, descripcion, sigue)
            self._proximo += 1
            self._activas.append(vigilancia)
        return vigilancia

    def pendientes(self) -> list[str]:
        with self._candado:
            return [v.descripcion for v in self._activas]

    def terminadas(self) -> list[str]:
        """Las que ya no siguen, y se dejan de vigilar."""
        with self._candado:
            activas = list(self._activas)
        listas = []
        for vigilancia in activas:
            try:
                sigue = vigilancia.sigue()
            except Exception:
                sigue = False  # si ya no se puede mirar, se da por terminada
            if not sigue:
                listas.append(vigilancia)
        with self._candado:
            self._activas = [v for v in self._activas if v not in listas]
        return [v.descripcion for v in listas]
