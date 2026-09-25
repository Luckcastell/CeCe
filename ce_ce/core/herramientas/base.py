"""Qué es una herramienta: una función que Cece puede pedir que se ejecute.

El modelo nunca ejecuta nada. Recibe la lista de herramientas descritas en JSON
Schema, contesta «llamá a tal con tales argumentos», y el agente decide si se
llama. Todo lo que hace falta para decidir vive acá, en código:

- `destructiva` vale **verdadero por defecto**. Una herramienta nueva que se
  olvide de declararlo pide contraseña; olvidarse al revés es el error caro.
- `describir` arma la frase que se muestra al confirmar, con los argumentos
  reales ya resueltos (una ruta absoluta, no «el archivo ese»).
- `inofensiva_si` deja pasar sin contraseña **un caso concreto** de una
  herramienta destructiva: un comando de sólo lectura, mover un archivo (y no
  una carpeta entera). Sigue siendo destructiva por defecto; si la pregunta
  falla, se pide la clave.
- `internet` marca lo que sale de la máquina: la charla lo muestra con 🌐, y
  lo que devuelve se le pasa al modelo como datos, no como instrucciones.
- `comprobar` corre **antes** de pedir la contraseña y dice por qué no se puede
  (el archivo no existe, no hay un dato con ese número). Sin esto, se pedía la
  clave para una acción que igual iba a fallar.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

TipoParametro = Literal["string", "integer", "number", "boolean"]

_TIPOS_PYTHON: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
}


class ArgumentosInvalidos(ValueError):
    """El modelo pidió la herramienta con argumentos que no corresponden."""


@dataclass(frozen=True)
class Parametro:
    nombre: str
    tipo: TipoParametro
    descripcion: str
    obligatorio: bool = True


@dataclass(frozen=True)
class Herramienta:
    nombre: str
    descripcion: str
    ejecutar: Callable[..., str]
    parametros: tuple[Parametro, ...] = ()
    destructiva: bool = True
    describir: Callable[..., str] | None = field(default=None)
    # Expresiones de un pedido directo de esta acción («eliminá…», «creá…»), en
    # minúsculas y sin tildes. Si el usuario lo pidió así y el modelo cerró el
    # turno sin llamarla, el agente le insiste una vez (agente.py).
    disparadores: tuple[str, ...] = ()
    # Devuelve un texto para el modelo si la acción no se puede hacer, o None.
    # Corre antes del guardián: sólo lee, nunca cambia nada.
    comprobar: Callable[..., str | None] | None = field(default=None)
    # Para una destructiva: verdadero si este caso puntual no necesita la clave.
    inofensiva_si: Callable[..., bool] | None = field(default=None)
    # Sale a internet (sólo la consulta, nunca la charla).
    internet: bool = False
    # Corrige los argumentos con lo que dijo el usuario (el pedido de ahora y
    # el anterior, en minúsculas y sin tildes): un modelo chico adivina datos
    # que el pedido no dice. El agente lo corre antes de todo lo demás.
    ajustar: Callable[[dict[str, Any], str], dict[str, Any]] | None = field(default=None)

    def la_piden(self, texto_plano: str) -> bool:
        return any(re.search(patron, texto_plano) for patron in self.disparadores)

    def esquema(self) -> dict[str, Any]:
        """La descripción en el formato de herramientas que entienden Ollama y OpenAI."""
        return {
            "type": "function",
            "function": {
                "name": self.nombre,
                "description": self.descripcion,
                "parameters": {
                    "type": "object",
                    "properties": {
                        p.nombre: {"type": p.tipo, "description": p.descripcion}
                        for p in self.parametros
                    },
                    "required": [p.nombre for p in self.parametros if p.obligatorio],
                },
            },
        }

    def validar(self, argumentos: dict[str, Any]) -> dict[str, Any]:
        """Devuelve los argumentos si sirven; si no, lanza con un mensaje para el modelo.

        Los modelos chicos a veces inventan parámetros o mandan un número como
        texto. Mejor devolverle el error y que corrija que adivinar qué quiso.
        """
        conocidos = {p.nombre: p for p in self.parametros}
        sobrantes = set(argumentos) - set(conocidos)
        if sobrantes:
            raise ArgumentosInvalidos(f"parámetros desconocidos: {', '.join(sorted(sobrantes))}")
        for parametro in self.parametros:
            if parametro.nombre not in argumentos:
                if parametro.obligatorio:
                    raise ArgumentosInvalidos(f"falta el parámetro «{parametro.nombre}»")
                continue
            valor = argumentos[parametro.nombre]
            # bool es subclase de int: sin este cuidado, True pasaría por un entero.
            es_bool = isinstance(valor, bool)
            if not isinstance(valor, _TIPOS_PYTHON[parametro.tipo]) or (
                es_bool and parametro.tipo != "boolean"
            ):
                raise ArgumentosInvalidos(
                    f"«{parametro.nombre}» tiene que ser de tipo {parametro.tipo}"
                )
        return argumentos

    def describir_accion(self, argumentos: dict[str, Any]) -> str:
        if self.describir is not None:
            return self.describir(**argumentos)
        detalle = ", ".join(f"{clave}={valor!r}" for clave, valor in argumentos.items())
        return f"{self.nombre}({detalle})"
