"""Qué dice Cece cuando habla sin que le hablen (Fase 6), sin GTK ni relojes.

La interfaz tiene el reloj (`ui/avisos.py`): cada tanto pregunta acá qué hay
que avisar. Así las reglas —cuándo un recordatorio «se pasó», cuándo la batería
merece un aviso y cuándo ya se avisó— se prueban sin esperar a nadie.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from ce_ce.core.herramientas.memoria import decir_cuando
from ce_ce.core.memoria import Recordatorio

# Con más atraso que esto, el recordatorio no sonó a tiempo (Ce.Ce estaba
# cerrada o la máquina suspendida) y se dice que se pasó.
ATRASO_TOLERADO = timedelta(minutes=5)
# Por debajo de esto, un segundo aviso: ya no es «conviene» sino «ya».
BATERIA_CRITICA = 5
# Cuánto tiene que subir la carga para volver a avisar: sin esto, un nivel que
# baila entre 15 y 16 avisaría a cada rato.
MARGEN_DE_BATERIA = 5


def texto_del_recordatorio(recordatorio: Recordatorio, ahora: datetime) -> str:
    if ahora - recordatorio.cuando > ATRASO_TOLERADO:
        cuando = decir_cuando(recordatorio.cuando, ahora)
        return f"Se pasó un recordatorio que era para {cuando}: {recordatorio.texto}"
    return f"Te recuerdo: {recordatorio.texto}"


class VigiaDeBateria:
    """Avisa una vez al bajar del umbral y otra al quedar crítica, no a cada rato."""

    def __init__(self, umbral: int) -> None:
        self.umbral = umbral
        self._avisado = False
        self._avisado_critico = False

    def revisar(self, a_bateria: bool, nivel: int | None) -> str | None:
        if self.umbral <= 0 or nivel is None:
            return None
        if not a_bateria or nivel > self.umbral + MARGEN_DE_BATERIA:
            # Enchufada, o cargó bastante: la próxima bajada vuelve a avisar.
            self._avisado = self._avisado_critico = False
            return None
        if nivel <= BATERIA_CRITICA and not self._avisado_critico:
            self._avisado = self._avisado_critico = True
            return f"Me queda {nivel} % de batería. Enchufá la computadora ya, que se apaga."
        if nivel <= self.umbral and not self._avisado:
            self._avisado = True
            return f"Me queda {nivel} % de batería. Conviene enchufar la computadora."
        return None
