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
    # Lo que dice el programa, no Cece: Ollama apagado, una respuesta cortada.
    AVISO = "aviso"


class Origen(Enum):
    ESCRITO = "escrito"
    VOZ = "voz"


@dataclass(frozen=True)
class Entrada:
    quien: Quien
    texto: str
    origen: Origen = Origen.ESCRITO
    momento: datetime = field(default_factory=datetime.now)
    # Sólo en las acciones: cómo terminó el pedido de confirmación
    # (el `value` de `Autorizacion`). Vacío en el resto.
    autorizacion: str = ""
    # Sólo en las acciones: por qué falló, si se autorizó pero no se pudo hacer.
    error: str = ""

    @property
    def se_hizo(self) -> bool:
        """En una acción, si se autorizó y además salió bien."""
        return self.autorizacion in ("no hace falta", "concedida") and not self.error

    @property
    def motivo(self) -> str:
        """En una acción que no se hizo, por qué."""
        return f"falló: {self.error}" if self.error else self.autorizacion
