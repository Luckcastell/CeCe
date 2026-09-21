"""Elige el motor según la configuración. Los paneles y la consola nunca importan uno concreto."""

from __future__ import annotations

from ce_ce.core.cerebro.motor import Motor
from ce_ce.core.cerebro.ollama import MotorOllama
from ce_ce.core.config import ConfigCerebro


def crear_motor(config: ConfigCerebro) -> Motor:
    if config.motor == "ollama":
        return MotorOllama(
            config.direccion, config.modelo, config.temperatura, config.contexto, config.razonar
        )
    # `config.py` ya descartó cualquier otro nombre; llegar acá es un error de código.
    raise ValueError(f"Motor desconocido: {config.motor}")
