"""Mapas: dónde queda un lugar, cómo llegar, horarios y teléfonos (29/09/2026).

Modo A del plan (PLAN.md, Fase 10): OpenStreetMap para todo lo que puede
(`sysint/osm.py`), y abrir Google Maps en el navegador para lo demás —el
tráfico, el colectivo, lo que OSM no tenga—: gratis, sin clave. El modo B
(Google Places y Routes, con un interruptor) va a usar estas mismas
herramientas.

**Desde dónde**: el lugar que nombre el pedido («desde el trabajo») si está
guardado, o si no se busca; si no nombra ninguno, el lugar predeterminado
(Preferencias → Memoria → Lugares); si tampoco hay, se pregunta. Siempre se
dice desde dónde se calculó.

Los tiempos de OSM son **sin tráfico**, y se dice. Todo sale a internet
(`internet=True`) y sólo lee, salvo guardar y borrar lugares (la memoria de
Cece): borrar pide la contraseña, como un contacto.
"""

from __future__ import annotations

import math
import re
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from ce_ce.core.cerebro.normalizar import plano
from ce_ce.core.herramientas import horarios
from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.core.memoria import Lugar, Memoria, SinMemoria

Punto = tuple[float, float]  # (latitud, longitud)
Abrir = Callable[[str], None]

MEDIOS = ("auto", "a pie", "bici", "transporte público")
# Algo genérico («una farmacia») se busca en radios que crecen, con muchos
# resultados, y gana el más cercano. Nominatim no devuelve los más cercanos
# sino los primeros que encuentra: con 5 resultados en 5 km, la farmacia
# «más cercana» quedaba a 1,5 km habiendo una a 230 m (30/09/2026).
RADIOS_KM = (0.7, 2.0, 10.0)
# Un nombre propio se busca primero en esta zona, y si no hay, en todos lados.
RADIO_NOMBRE_KM = 30.0
# Más lejos que esto, un nombre propio sólo gana si no hay nada más cerca.
LEJOS_KM = 100.0
RESULTADOS_CERCA = 50
# Los tipos de comercio que se piden por su tipo, no por su nombre (y cómo
# buscarlos). El resto es un nombre propio: manda la relevancia de OSM.
_GENERICOS = {
    "farmacia": "farmacia", "supermercado": "supermercado", "super": "supermercado",
    "chino": "supermercado", "almacen": "almacén", "kiosco": "kiosco", "quiosco": "kiosco",
    "maxikiosco": "kiosco", "panaderia": "panadería", "verduleria": "verdulería",
    "carniceria": "carnicería", "ferreteria": "ferretería", "restaurante": "restaurante",
    "restoran": "restaurante", "cafe": "café", "cafeteria": "café", "bar": "bar",
    "heladeria": "heladería", "pizzeria": "pizzería", "banco": "banco", "cajero": "cajero",
    "nafta": "estación de servicio", "estacion de servicio": "estación de servicio",
    "hospital": "hospital", "clinica": "clínica", "guardia": "hospital",
    "veterinaria": "veterinaria", "gimnasio": "gimnasio", "libreria": "librería",
    "correo": "correo", "comisaria": "comisaría", "lavadero": "lavadero",
    "cerrajeria": "cerrajería", "optica": "óptica", "parrilla": "restaurante",
}  # fmt: skip
# Lo que acompaña a un tipo sin cambiarlo: «alguna farmacia cerca», «el súper
# de a la vuelta», «la farmacia más cercana».
_RELLENO = {
    "un", "una", "uno", "algun", "alguna", "alguno", "el", "la", "los", "las", "mas",
    "cerca", "cercana", "cercano", "cercanas", "cercanos", "de", "a", "vuelta", "aca",
    "por", "aqui", "ahi", "abierta", "abierto", "casa", "mi", "barrio", "zona", "que",
    "hay", "esta", "este", "esa", "ese",
}  # fmt: skip
_SIN_ORIGEN = (
    "No sé desde dónde calcularlo: no dijo desde dónde y no hay un lugar "
    "predeterminado. Preguntale desde dónde sale (o que guarde su casa en "
    "Preferencias → Memoria → Lugares)."
)


class SinMapa(Exception):
    """El servicio de mapas no contestó. Lleva un mensaje para el modelo."""


@dataclass(frozen=True)
class Sitio:
    nombre: str
    direccion: str
    punto: Punto
    tipo: str = ""
    horario: str = ""  # como lo guarda OSM («Mo-Fr 09:00-18:00»)
    telefono: str = ""
    web: str = ""
    # Lo que se le pasa a Google Maps: la dirección escrita, no el punto. Con
    # las coordenadas, Google elegía el comercio de ese punto («Oi2 S.R.L.»)
    # o el número de al lado (848 por 850) (30/09/2026).
    para_maps: str = ""

    def en_maps(self) -> str:
        if self.para_maps:
            return self.para_maps
        if self.nombre and self.nombre not in self.direccion:
            return f"{self.nombre}, {self.direccion}"
        return self.direccion


@dataclass(frozen=True)
class Ruta:
    metros: float
    segundos: float


class ServicioDeMapas(Protocol):
    def buscar(
        self, texto: str, cerca_de: Punto | None = None, radio_km: float | None = None,
        limite: int = 5,
    ) -> list[Sitio]: ...  # fmt: skip

    def ruta(self, desde: Punto, hasta: Punto, medio: str = "auto") -> Ruta | None: ...


def resumen_de_uso(filas: list[tuple[str, str, str]]) -> str:
    """Lo anotado (qué, tipo, qué faltó), en castellano: cuánto habría
    ayudado Google. Vacío si no hubo pedidos."""
    if not filas:
        return ""
    datos = [f for f in filas if f[0] == "datos"]
    sin_horario = sum("horario" in f[2] for f in datos)
    sin_telefono = sum("teléfono" in f[2] for f in datos)
    trafico = sum(f[0] == "trafico" for f in filas)
    transporte = sum(f[0] == "transporte" for f in filas)
    no_encontrados = sum(f[0] == "no_encontrado" for f in filas)
    con_google = (
        sum(1 for f in datos if f[2]) + trafico + transporte + no_encontrados
    )  # lo que Google habría contestado (o intentado)
    partes = [f"{len(filas)} pedidos de mapas"]
    if datos:
        partes.append(
            f"{len(datos)} de horarios o teléfonos: sin horario {sin_horario}, "
            f"sin teléfono {sin_telefono}"
        )
    if trafico:
        partes.append(f"{trafico} de tráfico")
    if transporte:
        partes.append(f"{transporte} en transporte público")
    if no_encontrados:
        partes.append(f"{no_encontrados} lugares no encontrados")
    partes.append(f"Google habría servido en {con_google}")
    return "; ".join(partes) + "."


def distancia_km(a: Punto, b: Punto) -> float:
    """En línea recta (haversine)."""
    latitud_a, longitud_a, latitud_b, longitud_b = map(math.radians, (*a, *b))
    h = (
        math.sin((latitud_b - latitud_a) / 2) ** 2
        + math.cos(latitud_a) * math.cos(latitud_b) * math.sin((longitud_b - longitud_a) / 2) ** 2
    )
    return 2 * 6371 * math.asin(math.sqrt(h))


def decir_distancia(km: float) -> str:
    if km < 1:
        return f"{round(km * 1000, -1):.0f} metros"
    return f"{km:.1f} km".replace(".", ",") if km < 20 else f"{km:.0f} km"


def decir_tiempo(segundos: float) -> str:
    """«unos 13 minutos», «alrededor de 1 hora y 30 minutos»: para decirlo en
    voz alta (lo largo, redondeado a 5 minutos)."""
    minutos = max(1, round(segundos / 60))
    if minutos < 60:
        return f"unos {minutos} minuto{'s' if minutos != 1 else ''}"
    horas, resto = divmod(5 * round(minutos / 5), 60)
    dicho = f"{horas} hora{'s' if horas != 1 else ''}"
    return f"alrededor de {dicho}" + (f" y {resto} minutos" if resto else "")


def medio_de(texto: str) -> str:
    """«caminando», «en bici», «en colectivo» → uno de MEDIOS."""
    t = plano(texto)
    if re.search(r"\b(pie|caminando|camino|caminar)\b", t):
        return "a pie"
    if re.search(r"\b(bici|bicicleta)\b", t):
        return "bici"
    if re.search(r"\b(colectivo|bondi|subte|tren|transporte|omnibus|micro)\b", t):
        return "transporte público"
    return "auto"


def tipo_generico(texto: str) -> str:
    """«alguna farmacia cerca» → «farmacia»; «el súper de a la vuelta» →
    «supermercado»; un nombre propio («Museo de Bellas Artes») → ""."""
    palabras = re.findall(r"\w+", plano(texto))
    if not palabras:
        return ""
    for largo in (3, 2, 1):  # «estación de servicio» antes que «estación»
        for i in range(len(palabras) - largo + 1):
            juntas = " ".join(palabras[i : i + largo])
            singular = re.sub(r"e?s$", "", juntas) if largo == 1 else juntas
            tipo = _GENERICOS.get(juntas) or _GENERICOS.get(singular)
            if tipo:
                resto = palabras[:i] + palabras[i + largo :]
                # Si queda algo que no es relleno, es un nombre («Farmacia Sol»).
                return tipo if all(p in _RELLENO for p in resto) else ""
    return ""


def enlace_de_busqueda(texto: str) -> str:
    return "https://www.google.com/maps/search/?api=1&query=" + urllib.parse.quote(texto)


def enlace_de_ruta(desde: Punto | str, hasta: Punto | str, medio: str = "auto") -> str:
    modos = {"auto": "driving", "a pie": "walking", "bici": "bicycling",
             "transporte público": "transit"}  # fmt: skip

    def lugar(x: Punto | str) -> str:
        return f"{x[0]:.6f},{x[1]:.6f}" if isinstance(x, tuple) else x

    datos = {"api": "1", "origin": lugar(desde), "destination": lugar(hasta),
             "travelmode": modos.get(medio, "driving")}  # fmt: skip
    return "https://www.google.com/maps/dir/?" + urllib.parse.urlencode(datos)


def herramientas_de_mapas(
    servicio: ServicioDeMapas,
    memoria: Memoria | None,
    abrir: Abrir,
    reloj: Callable[[], datetime] = datetime.now,
) -> list[Herramienta]:
    pedido = [""]

    def anotar(que: str, tipo: str = "", falto: str = "") -> None:
        """Fase 2: qué habría resuelto Google (nunca el nombre ni la dirección)."""
        if memoria is not None:
            memoria.anotar_uso_de_mapas(que, tipo, falto)

    def recordar_pedido(argumentos: dict[str, Any], dicho: str) -> dict[str, Any]:
        pedido[0] = dicho
        return argumentos

    def guardado(nombre: str) -> Lugar | None:
        return memoria.lugar(nombre) if memoria is not None and nombre.strip() else None

    def predeterminado() -> Lugar | None:
        return memoria.lugar_predeterminado() if memoria is not None else None

    def buscar_lugares(texto: str, cerca_de: Punto | None) -> tuple[list[Sitio], bool]:
        """Los lugares, en orden, y si era algo genérico (ordenado por cercanía).

        Genérico («una farmacia»): en radios que crecen, muchos resultados, el
        más cercano primero. Nombre propio: la relevancia de OSM, con lo que se
        llama como lo pedido adelante (`ordenar`)."""
        texto = sin_articulo(texto)
        tipo = tipo_generico(texto)
        if tipo and cerca_de is not None:
            for radio in RADIOS_KM:
                encontrados = servicio.buscar(tipo, cerca_de, radio, limite=RESULTADOS_CERCA)
                if encontrados:
                    encontrados.sort(key=lambda s: distancia_km(cerca_de, s.punto))
                    return encontrados, True
            return [], True
        # Un nombre propio, primero en la zona: en todo el mundo, «museo de bellas
        # artes» traía nueve de otros países y ninguno de Buenos Aires.
        encontrados = []
        if cerca_de is not None:
            encontrados = servicio.buscar(texto, cerca_de, RADIO_NOMBRE_KM, limite=10)
        if not encontrados:
            encontrados = servicio.buscar(texto, cerca_de, limite=10)
        return ordenar(encontrados, texto, cerca_de), False

    def origen(desde: str) -> tuple[Punto, str, str] | str:
        """(punto, cómo decirlo, cómo pasárselo a Google Maps), o un texto
        para el modelo."""
        if desde.strip():
            lugar = guardado(desde)
            if lugar is not None:
                return _punto(lugar), f"desde {lugar.nombre}", lugar.direccion
            cerca = predeterminado()
            encontrados, _generico = buscar_lugares(desde, _punto(cerca) if cerca else None)
            if not encontrados:
                return f"No encontré «{desde}» en el mapa: preguntale una dirección más completa."
            sitio = encontrados[0]
            return sitio.punto, f"desde {sitio.direccion}", sitio.en_maps()
        lugar = predeterminado()
        if lugar is None:
            return _SIN_ORIGEN
        return _punto(lugar), f"desde {lugar.nombre}", lugar.direccion

    def resolver_destino(texto: str, cerca_de: Punto | None) -> tuple[Sitio, str] | str:
        """El lugar, y una nota si hubo que elegir el más cercano."""
        lugar = guardado(texto)
        if lugar is not None:
            return Sitio(lugar.nombre, lugar.direccion, _punto(lugar),
                         para_maps=lugar.direccion), ""  # fmt: skip
        encontrados, generico = buscar_lugares(texto, cerca_de)
        if not encontrados:
            anotar("no_encontrado")
            return f"No encontré «{texto}» en el mapa (OpenStreetMap). Probá con la dirección."
        nota = " (el más cercano)" if generico and len(encontrados) > 1 else ""
        return encontrados[0], nota

    # --- Las herramientas ---------------------------------------------------------

    def donde_queda(lugar: str) -> str:
        cerca = predeterminado()
        punto = _punto(cerca) if cerca else None
        try:
            encontrados, _generico = buscar_lugares(lugar, punto)
        except SinMapa as error:
            return str(error)
        if not encontrados:
            anotar("no_encontrado")
            return f"No encontré «{lugar}» en el mapa (OpenStreetMap)."
        anotar("lugar", encontrados[0].tipo)
        filas = []
        for sitio in encontrados[:3]:
            fila = f"{_nombre(sitio)}: {sitio.direccion}"
            if cerca is not None and punto is not None:
                fila += (
                    f" (a {decir_distancia(distancia_km(punto, sitio.punto))} de {cerca.nombre}"
                    ", en línea recta)"
                )
            filas.append(fila)
        return "Encontré en OpenStreetMap: " + "; ".join(filas) + "."

    def como_llego(destino: str, desde: str = "", medio: str = "") -> str:
        medio = medio_de(medio or pedido[0])
        try:
            salida = origen(desde)
            if isinstance(salida, str):
                return salida
            punto, de_donde, salida_maps = salida
            llegada = resolver_destino(destino, punto)
            if isinstance(llegada, str):
                return llegada
            sitio, nota = llegada
            if medio == "transporte público":
                # OSM no tiene los recorridos de colectivos: Google Maps, en el navegador.
                abrir(enlace_de_ruta(salida_maps, sitio.en_maps(), medio))
                anotar("transporte")
                return (
                    f"Abrí Google Maps con el recorrido en transporte público {de_donde} hasta "
                    f"{_nombre(sitio)} ({sitio.direccion}){nota}. Contale que ahí ve las "
                    "líneas y los horarios."
                )
            ruta = servicio.ruta(punto, sitio.punto, medio)
        except SinMapa as error:
            return str(error)
        anotar("ruta")
        if ruta is None:
            return f"No encontré un camino {de_donde} hasta {_nombre(sitio)} {medio}."
        como = {"auto": "en auto", "a pie": "caminando", "bici": "en bici"}[medio]
        # El usuario lo comparó con Google Maps: 9 minutos contra 21 (30/09/2026).
        sin_trafico = (
            ", sin contar el tráfico. Aclarale que en la ciudad el tiempo real suele ser "
            "bastante más (a veces el doble) y que, si quiere, le abrís Google Maps con el "
            "tráfico de ahora"
            if medio == "auto"
            else ""
        )
        desde_dicho = de_donde[0].upper() + de_donde[1:]
        return (
            f"{desde_dicho} hasta {_nombre(sitio)} ({sitio.direccion}){nota}: "
            f"{decir_distancia(ruta.metros / 1000)}, {decir_tiempo(ruta.segundos)} "
            f"{como}{sin_trafico}."
        )

    def cuanto_tardo_ahora(destino: str, desde: str = "") -> str:
        try:
            salida = origen(desde)
            if isinstance(salida, str):
                return salida
            punto, de_donde, salida_maps = salida
            llegada = resolver_destino(destino, punto)
            if isinstance(llegada, str):
                return llegada
            sitio, nota = llegada
            ruta = servicio.ruta(punto, sitio.punto, "auto")
        except SinMapa as error:
            return str(error)
        abrir(enlace_de_ruta(salida_maps, sitio.en_maps(), "auto"))
        anotar("trafico")
        sin = (
            f"Sin tráfico serían {decir_tiempo(ruta.segundos)} "
            f"({decir_distancia(ruta.metros / 1000)}). "
            if ruta is not None
            else ""
        )
        return (
            f"{sin}El tráfico de ahora no lo tengo (sólo con Google Maps): abrí Google Maps "
            f"con la ruta {de_donde} hasta {_nombre(sitio)}{nota}, para que lo vea ahí. "
            "Decile las dos cosas."
        )

    def datos_de_un_lugar(lugar: str) -> str:
        cerca = predeterminado()
        try:
            llegada = resolver_destino(lugar, _punto(cerca) if cerca else None)
        except SinMapa as error:
            return str(error)
        if isinstance(llegada, str):
            return llegada
        sitio, nota = llegada
        partes = [f"{_nombre(sitio)} ({sitio.direccion}){nota}."]
        if sitio.horario:
            partes.append(horarios.estado(sitio.horario, reloj()))
        if sitio.telefono:
            partes.append(f"Teléfono: {sitio.telefono}.")
        if sitio.web:
            partes.append(f"Web: {sitio.web}.")
        faltan = [
            que for que, dato in (("el horario", sitio.horario), ("el teléfono", sitio.telefono))
            if not dato
        ]  # fmt: skip
        anotar("datos", sitio.tipo, ",".join(q.split()[-1] for q in faltan))
        if faltan:
            partes.append(
                f"OpenStreetMap no tiene cargado {' ni '.join(faltan)}. Podés buscarlo en la "
                "web (buscar_en_la_web, y decí de qué página salió) u ofrecerle abrirlo en "
                "Google Maps (abrir_en_el_mapa, donde suele estar)."
            )
        return " ".join(partes)

    def abrir_en_el_mapa(lugar: str, hasta: str = "", medio: str = "") -> str:
        """Sin `hasta`, el lugar; con `hasta`, la ruta desde `lugar` (o desde el
        predeterminado si `lugar` está vacío)."""
        if not hasta.strip():
            sitio = guardado(lugar)
            abrir(enlace_de_busqueda(sitio.direccion if sitio else lugar))
            return f"Abrí «{lugar}» en Google Maps, en el navegador."
        salida = origen(lugar)
        if isinstance(salida, str):
            return salida
        _punto_de_salida, de_donde, salida_maps = salida
        llegada = guardado(hasta)
        abrir(enlace_de_ruta(salida_maps, llegada.direccion if llegada else hasta,
                             medio_de(medio)))  # fmt: skip
        return f"Abrí Google Maps con la ruta {de_donde} hasta {hasta}, en el navegador."

    def ver_lugares() -> str:
        lugares = memoria.lugares() if memoria is not None else []
        if not lugares:
            return "No hay lugares guardados (se agregan en Preferencias → Memoria → Lugares)."
        filas = [
            f"{g.nombre}: {g.direccion}" + (" (el predeterminado)" if g.predeterminado else "")
            for g in lugares
        ]
        return "Lugares guardados: " + "; ".join(filas) + "."

    def guardar_lugar(nombre: str, direccion: str) -> str:
        if memoria is None:
            return "No tengo dónde guardar lugares."
        if not _dicha(direccion, pedido[0]):
            return (
                f"No lo guardé: el usuario no dijo la dirección «{direccion}». Nunca inventes "
                "una dirección: preguntale cuál es."
            )
        if guardado(nombre) is not None:
            return (
                f"Ya hay un lugar «{nombre}»: para cambiarlo, que lo borre y lo vuelva a "
                "guardar (o en Preferencias → Memoria → Lugares)."
            )
        cerca = predeterminado()
        try:
            encontrados = servicio.buscar(direccion, _punto(cerca) if cerca else None, limite=1)
        except SinMapa as error:
            return str(error)
        if not encontrados:
            return (
                f"No encontré «{direccion}» en el mapa: pedile la dirección con el número y "
                "la ciudad."
            )
        sitio = encontrados[0]
        try:
            nuevo = memoria.guardar_lugar(nombre, sitio.direccion, *sitio.punto)
        except (SinMemoria, ValueError) as error:
            return f"No lo guardé: {error}"
        extra = " Quedó como el predeterminado (el origen si no dice otro)." if (
            nuevo.predeterminado
        ) else ""  # fmt: skip
        return (
            f"Guardé «{nuevo.nombre}»: {sitio.direccion}. Decile la dirección que encontré, "
            f"por si no es ésa.{extra}"
        )

    def comprobar_borrado(nombre: str) -> str | None:
        if guardado(nombre) is None:
            return f"No hay un lugar guardado «{nombre}». {ver_lugares()}"
        return None

    def borrar_lugar(nombre: str) -> str:
        lugar = guardado(nombre)
        if lugar is None or memoria is None or not memoria.borrar_lugar(lugar.numero):
            return f"No hay un lugar guardado «{nombre}»."
        return f"Borré el lugar «{lugar.nombre}»."

    def describir_borrado(nombre: str) -> str:
        lugar = guardado(nombre)
        if lugar is None:
            return f"Borrar el lugar «{nombre}»"
        return f"Borrar el lugar guardado «{lugar.nombre}» ({lugar.direccion})"

    def desde_y_medio(argumentos: dict[str, Any], dicho: str) -> dict[str, Any]:
        pedido[0] = dicho
        if not str(argumentos.get("medio") or "").strip():
            argumentos = {**argumentos, "medio": medio_de(dicho)}
        return argumentos

    parametro_desde = Parametro(
        "desde", "string",
        "Desde dónde, sólo si el usuario lo dijo («casa», «el trabajo», una dirección). "
        "Vacío: el lugar predeterminado.",
        False,
    )  # fmt: skip
    return [
        Herramienta(
            nombre="donde_queda",
            descripcion=(
                "Dónde queda un lugar, una dirección o un comercio («¿dónde queda el "
                "Obelisco?», «¿hay una farmacia cerca?»), con la distancia desde el lugar "
                "predeterminado del usuario."
            ),
            parametros=(Parametro("lugar", "string", "Lo que busca, como lo dijo."),),
            ejecutar=donde_queda,
            destructiva=False,
            internet=True,
            describir=lambda lugar: f"Buscar «{lugar}» en el mapa",
            disparadores=(
                r"\bdonde queda\b",
                r"\b(hay|habra) (una?|algun[ao]?) .*\b(cerca|por aca|cercan[oa])\b",
            ),
        ),
        Herramienta(
            nombre="como_llego",
            descripcion=(
                "Distancia y tiempo para ir a un lugar: en auto (sin tráfico), a pie, en "
                "bici o en transporte público (esto último lo abre en Google Maps). «¿Cómo "
                "llego a…?», «¿cuánto tardo caminando de casa al trabajo?»."
            ),
            parametros=(
                Parametro("destino", "string", "Adónde va."),
                parametro_desde,
                Parametro("medio", "string", "auto, a pie, bici o transporte público.", False),
            ),
            ejecutar=como_llego,
            destructiva=False,
            internet=True,
            ajustar=desde_y_medio,
            describir=lambda destino, desde="", medio="": f"Calcular cómo llegar a {destino}",
            disparadores=(
                r"\bcomo (llego|voy|ir|se llega)\b",
                r"^(?!.*\btrafico\b).*\bcuanto (tardo|tarda|demoro|se tarda|tardamos)\b",
                r"\b(distancia|cuantos (km|kilometros))\b",
            ),
        ),
        Herramienta(
            nombre="cuanto_tardo_ahora",
            descripcion=(
                "Cuánto se tarda AHORA en auto, con el tráfico: da el tiempo sin tráfico y "
                "abre Google Maps con la ruta para ver el tráfico en vivo."
            ),
            parametros=(Parametro("destino", "string", "Adónde va."), parametro_desde),
            ejecutar=cuanto_tardo_ahora,
            destructiva=False,
            internet=True,
            ajustar=recordar_pedido,
            describir=lambda destino, desde="": f"Ver el tráfico hasta {destino}",
            disparadores=(r"\btrafico\b",),
        ),
        Herramienta(
            nombre="datos_de_un_lugar",
            descripcion=(
                "El horario (y si está abierto ahora), el teléfono y la web de un comercio o "
                "lugar: «¿a qué hora cierra la farmacia?», «¿está abierto el super?». Para "
                "el teléfono de una PERSONA, buscar_contacto."
            ),
            parametros=(Parametro("lugar", "string", "El comercio o lugar."),),
            ejecutar=datos_de_un_lugar,
            destructiva=False,
            internet=True,
            describir=lambda lugar: f"Buscar los datos de «{lugar}»",
            disparadores=(
                # `normalizar` lleva «abre» y «cierra» a voseo («abrí», «cerrá»).
                r"\b(a|hasta) que hora (abre|abri|cierra|cerra|atiende)n?\b",
                r"\besta abiert[oa]\b",
                r"\bhorarios? de\b",
            ),
        ),
        Herramienta(
            nombre="abrir_en_el_mapa",
            descripcion=(
                "Abre Google Maps en el navegador: un lugar («mostrame el Obelisco en el "
                "mapa») o una ruta (con «hasta»)."
            ),
            parametros=(
                Parametro("lugar", "string", "El lugar, o el origen si hay «hasta»."),
                Parametro("hasta", "string", "El destino, si es una ruta.", False),
                Parametro("medio", "string", "auto, a pie, bici o transporte público.", False),
            ),
            ejecutar=abrir_en_el_mapa,
            destructiva=False,
            describir=lambda lugar, hasta="", medio="": f"Abrir «{hasta or lugar}» en Google Maps",
            disparadores=(r"\b(en el|en un) mapa\b", r"\bgoogle maps\b"),
        ),
        Herramienta(
            nombre="ver_lugares",
            descripcion=(
                "Los lugares guardados del usuario (casa, trabajo…) y cuál es el predeterminado."
            ),
            ejecutar=ver_lugares,
            destructiva=False,
            describir=lambda: "Ver los lugares guardados",
            disparadores=(r"\b(mis lugares|lugares guardados|que lugares (tengo|hay))\b",),
        ),
        Herramienta(
            nombre="guardar_lugar",
            descripcion=(
                "Guarda un lugar con nombre («guardá Florida 100 como el trabajo»), para "
                "después decir «desde el trabajo». La dirección, tal como la dijo."
            ),
            parametros=(
                Parametro("nombre", "string", "Cómo lo llama: casa, trabajo, facultad…"),
                Parametro("direccion", "string", "La dirección, como la dijo el usuario."),
            ),
            ejecutar=guardar_lugar,
            destructiva=False,  # no pisa: si ya hay uno con ese nombre, lo dice
            internet=True,
            ajustar=recordar_pedido,
            describir=lambda nombre, direccion: f"Guardar el lugar «{nombre}»",
            disparadores=(
                r"\bguarda(me)? (esta|la|mi) direccion\b",
                r"\b(guarda|anota)(me|la|lo)? .*\bcomo (mi |el |la )?"
                r"(casa|trabajo|oficina|facultad|lugar)\b",
            ),
        ),
        Herramienta(
            nombre="borrar_lugar",
            descripcion="Borra un lugar guardado. Requiere confirmación.",
            parametros=(Parametro("nombre", "string", "El nombre del lugar."),),
            ejecutar=borrar_lugar,
            destructiva=True,
            comprobar=comprobar_borrado,
            describir=describir_borrado,
            disparadores=(r"\b(borra|elimina|saca)(me)? (el lugar|de mis lugares)\b",),
        ),
    ]


def sin_articulo(texto: str) -> str:
    """«el Obelisco» → «Obelisco»: con el artículo, Nominatim prefería «El
    Obelisco» de Salta, a 1400 km (29/09/2026)."""
    return re.sub(r"^\s*(el|la|los|las|un|una|al|del)\s+", "", texto.strip(), flags=re.I)


def coincide(sitio: Sitio, buscado: str) -> int:
    """0 si se llama como lo pedido («el Obelisco» es «Obelisco»); 1 si tiene
    todas sus palabras («museo de bellas artes» en «Museo Nacional de Bellas
    Artes», que antes no contaba y Cece terminaba buscando en la web); 2 si
    no («Terminal de Combis Obelisco» para «Obelisco» es 1, no 0)."""
    nombre, pedido = _palabras(sitio.nombre), _palabras(buscado)
    if nombre == pedido:
        return 0
    return 1 if set(pedido) <= set(nombre) else 2


def ordenar(sitios: list[Sitio], buscado: str, cerca_de: Punto | None) -> list[Sitio]:
    """Primero lo que se llama como lo pedido (entre esos, el más cercano: «El
    Obelisco» de Salta perdía con el de acá); después lo que tiene sus
    palabras, y el resto, en el orden de relevancia de OSM. Sólo por
    cercanía, «¿cómo llego al Obelisco?» iba a la Terminal de Combis
    Obelisco (29/09/2026). Y lo que queda a más de `LEJOS_KM`, después de lo
    cercano: «museo de bellas artes» era el de Salta, que se llama así, y no
    el Nacional, que tiene esas palabras (30/09/2026)."""

    def clave(par: tuple[int, Sitio]) -> tuple[bool, int, float]:
        indice, sitio = par
        nivel = coincide(sitio, buscado)
        lejos = cerca_de is not None and distancia_km(cerca_de, sitio.punto) > LEJOS_KM
        if nivel == 0 and cerca_de is not None:
            return lejos, nivel, distancia_km(cerca_de, sitio.punto)
        return lejos, nivel, indice

    return [s for _i, s in sorted(enumerate(sitios), key=clave)]


def _palabras(texto: str) -> list[str]:
    sueltas = {"el", "la", "los", "las", "un", "una", "al", "del", "de"}
    palabras = re.findall(r"\w+", plano(texto))
    return [p for p in palabras if p not in sueltas] or palabras


def _punto(lugar: Lugar) -> Punto:
    return lugar.latitud, lugar.longitud


def _nombre(sitio: Sitio) -> str:
    return f"{sitio.nombre} ({sitio.tipo})" if sitio.tipo and sitio.tipo not in plano(
        sitio.nombre
    ) else sitio.nombre  # fmt: skip


def _dicha(direccion: str, pedido: str) -> bool:
    """¿La dijo el usuario? Los números tienen que estar, y casi todas las
    palabras (el modelo agrega «Buenos Aires» o cambia «av.» por «avenida»)."""
    palabras = re.findall(r"\w+", plano(direccion))
    dichas = set(re.findall(r"\w+", pedido))
    if not palabras:
        return False
    if any(p.isdigit() and p not in dichas for p in palabras):
        return False
    return sum(p in dichas for p in palabras) >= max(1, len(palabras) // 2)
