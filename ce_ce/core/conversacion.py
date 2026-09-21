"""La transcripción que se muestra en la interfaz: quién dijo qué y por dónde.

No es lo mismo que el historial que ve el modelo (`cerebro/mensajes.py`): acá
no hay resultados crudos de herramientas ni el mensaje de sistema, y sí hay algo
que al modelo no le importa: si lo dijiste en voz alta o lo escribiste. Mostrar
lo dictado tal como lo entendió Whisper es la forma de darse cuenta de que
entendió mal.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class Quien(Enum):
    USUARIO = "usuario"
    CECE = "cece"
    # Las acciones que ejecutó Cece, y las que se cancelaron.
    ACCION = "accion"


class Origen(Enum):
    ESCRITO = "escrito"
    VOZ = "voz"


@dataclass(frozen=True)
class Entrada:
    quien: Quien
    texto: str
    origen: Origen = Origen.ESCRITO
    momento: datetime = field(default_factory=datetime.now)
