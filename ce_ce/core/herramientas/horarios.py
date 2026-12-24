"""Los horarios de OpenStreetMap (`opening_hours`), dichos como se dicen acá.

OSM los guarda con una sintaxis propia: «Mo-Fr 09:00-13:00,16:00-20:00; Sa
09:00-13:00; Su off». El modelo local la interpretaría mal (cuál es el día,
si está abierto ahora), así que se traduce en código (29/09/2026).

Se entienden los casos comunes: días sueltos y rangos, varios horarios por
día, pasar la medianoche, «24/7», «off»/«closed», y que una regla posterior
pise a una anterior para los mismos días (así lo define OSM). Lo demás
—meses, feriados con fecha, amanecer, comentarios— no se adivina: `leer`
devuelve None y se muestra el texto tal cual.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

_DIAS = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")
_NOMBRES = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_PLURALES = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábados", "domingos")
_TRAMO = re.compile(r"^(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})$")
_DIA = r"(?:Mo|Tu|We|Th|Fr|Sa|Su)"
_SELECTOR = re.compile(rf"^{_DIA}(?:-{_DIA})?(?:,{_DIA}(?:-{_DIA})?)*$")

Tramo = tuple[int, int]  # minutos desde la medianoche; el fin puede pasar de 1440


@dataclass(frozen=True)
class Horario:
    """Los tramos de cada día de la semana (0 = lunes)."""

    dias: tuple[tuple[Tramo, ...], ...]
    # Lo de los feriados («PH off»), dicho: no se sabe qué días son.
    feriados: str = ""

    def abierto(self, ahora: datetime) -> bool:
        minuto = ahora.hour * 60 + ahora.minute
        hoy = ahora.weekday()
        ayer = (hoy - 1) % 7
        if any(inicio <= minuto < fin for inicio, fin in self.dias[hoy]):
            return True
        # Lo de ayer que pasó la medianoche («20:00-02:00»).
        return any(fin > 1440 and minuto < fin - 1440 for _i, fin in self.dias[ayer])

    def proximo_cambio(self, ahora: datetime) -> str:
        """«Cierra a las 20» o «abre mañana a las 9»."""
        minuto = ahora.hour * 60 + ahora.minute
        hoy = ahora.weekday()
        if self.abierto(ahora):
            for inicio, fin in self.dias[hoy]:
                if inicio <= minuto < fin:
                    if fin >= 1440 and inicio == 0 and fin - inicio >= 1440:
                        return "abre las 24 horas"
                    return f"cierra a las {_hora(fin % 1440)}"
            for _inicio, fin in self.dias[(hoy - 1) % 7]:
                if fin > 1440:
                    return f"cierra a las {_hora(fin - 1440)}"
        for dentro in range(8):
            dia = (hoy + dentro) % 7
            for inicio, _fin in sorted(self.dias[dia]):
                if dentro == 0 and inicio <= minuto:
                    continue
                cuando = ("hoy", "mañana")[dentro] if dentro < 2 else f"el {_NOMBRES[dia]}"
                return f"abre {cuando} a las {_hora(inicio)}"
        return "no tiene horarios cargados"

    def decir(self) -> str:
        """«de lunes a viernes de 9 a 13 y de 16 a 20; sábados de 9 a 13;
        domingos, cerrado»."""
        if all(d == ((0, 1440),) for d in self.dias):
            return "abre las 24 horas, todos los días"
        partes = []
        dia = 0
        while dia < 7:
            fin = dia
            while fin + 1 < 7 and self.dias[fin + 1] == self.dias[dia]:
                fin += 1
            if dia == 0 and fin == 6:
                cuando = "todos los días"
            elif fin == dia:
                cuando = _PLURALES[dia]
            elif fin == dia + 1:
                cuando = f"{_PLURALES[dia]} y {_PLURALES[fin]}"
            else:
                cuando = f"de {_NOMBRES[dia]} a {_NOMBRES[fin]}"
            tramos = self.dias[dia]
            if not tramos:
                partes.append(f"{cuando}, cerrado")
            else:
                horas = " y ".join(_tramo(t) for t in tramos)
                partes.append(f"{cuando} {horas}")
            dia = fin + 1
        if self.feriados:
            partes.append(f"feriados, {self.feriados}")
        return "; ".join(partes)


def leer(texto: str) -> Horario | None:
    """El horario, o None si usa algo que no se entiende (no se adivina)."""
    texto = texto.strip()
    if not texto:
        return None
    if texto == "24/7":
        return Horario(tuple(((0, 1440),) for _ in range(7)))
    dias: list[tuple[Tramo, ...]] = [() for _ in range(7)]
    feriados = ""
    for regla in (r.strip() for r in texto.split(";")):
        if not regla:
            continue
        # «09:00-13:00, 16:00-20:00»: la coma con espacio también vale.
        partes = re.sub(r"\s*,\s*", ",", regla).split()
        if len(partes) == 1:
            selector, horas = (None, partes[0]) if ":" in partes[0] else (partes[0], "")
        elif len(partes) == 2:
            selector, horas = partes
        else:
            return None
        if selector is not None and "PH" in selector.split(","):
            # «PH off», «Su,PH off»: los feriados aparte (no se sabe cuáles son).
            feriados = "cerrado" if horas in ("off", "closed") else ""
            if not feriados:
                leidos_ph = [_TRAMO.match(t) for t in horas.split(",")]
                if not all(leidos_ph):
                    return None
                feriados = " y ".join(_tramo(_minutos(m)) for m in leidos_ph if m)
            resto = ",".join(p for p in selector.split(",") if p != "PH")
            if not resto:
                continue
            selector = resto
        if selector is None:
            cuales = list(range(7))
        elif _SELECTOR.match(selector):
            cuales = _dias_de(selector)
        else:
            return None  # feriados, meses, semanas: no se adivina
        if horas in ("off", "closed", ""):
            if horas == "" and selector is not None:
                return None  # «Mo-Fr» solo no dice nada
            tramos: tuple[Tramo, ...] = ()
        else:
            leidos = [_TRAMO.match(t) for t in horas.split(",")]
            if not all(leidos):
                return None
            tramos = tuple(_minutos(m) for m in leidos if m)
            if any(fin <= inicio or fin > 2880 for inicio, fin in tramos):
                return None
        for dia in cuales:
            dias[dia] = tramos  # una regla posterior pisa a la anterior
    return Horario(tuple(dias), feriados)


def estado(texto: str, ahora: datetime) -> str:
    """Todo junto, para el modelo: «Ahora está abierto (cierra a las 20).
    Horario: …». Si no se entiende, el texto de OSM tal cual."""
    horario = leer(texto)
    if horario is None:
        return f"Horario cargado en OpenStreetMap (sin traducir): {texto}"
    ahora_esta = "abierto" if horario.abierto(ahora) else "cerrado"
    return f"Ahora está {ahora_esta} ({horario.proximo_cambio(ahora)}). Horario: {horario.decir()}."


def _dias_de(selector: str) -> list[int]:
    cuales: list[int] = []
    for pedazo in selector.split(","):
        desde, _, hasta = pedazo.partition("-")
        inicio = _DIAS.index(desde)
        fin = _DIAS.index(hasta) if hasta else inicio
        dia = inicio
        while True:
            if dia not in cuales:
                cuales.append(dia)
            if dia == fin:
                break
            dia = (dia + 1) % 7  # «Sa-Mo» da la vuelta
    return cuales


def _minutos(m: re.Match[str]) -> Tramo:
    inicio = int(m[1]) * 60 + int(m[2])
    fin = int(m[3]) * 60 + int(m[4])
    if fin <= inicio:
        fin += 1440  # pasa la medianoche
    return inicio, fin


def _hora(minutos: int) -> str:
    horas, resto = divmod(minutos % 1440, 60)
    return f"{horas}:{resto:02}" if resto else str(horas)


def _tramo(tramo: Tramo) -> str:
    inicio, fin = tramo
    if inicio == 0 and fin == 1440:
        return "las 24 horas"
    return f"de {_hora(inicio)} a {_hora(fin)}"
