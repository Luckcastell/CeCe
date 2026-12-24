"""OpenStreetMap: dónde queda un lugar y cómo llegar, gratis y sin clave (29/09/2026).

- **Nominatim** busca lugares y direcciones, con los datos que haya cargados
  (horario, teléfono, web: `extratags`).
- **Las rutas de FOSSGIS** (los servidores que usa openstreetmap.org) dan la
  distancia y el tiempo en auto, a pie o en bici, **sin tráfico**.

Son servidores de uso libre y moderado. Sus reglas: identificarse (el
`User-Agent` de `web.py`), no más de un pedido por segundo a Nominatim, y
guardar lo ya consultado en vez de volver a preguntarlo. Sólo viaja la
consulta y las coordenadas, nunca la charla.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from ce_ce.core.herramientas.mapas import Punto, Ruta, SinMapa, Sitio
from ce_ce.sysint import web

NOMINATIM = "https://nominatim.openstreetmap.org/search"
RUTAS = "https://routing.openstreetmap.de/routed-{perfil}/route/v1/driving/{desde};{hasta}"
PERFILES = {"auto": "car", "a pie": "foot", "bici": "bike"}
# Lo consultado vale un día: un lugar no se muda de un momento a otro.
VIGENCIA_S = 24 * 3600
_ESPERA_ENTRE_PEDIDOS_S = 1.1

# Los tipos más comunes, como se dicen (el resto no se nombra).
_TIPOS = {
    "pharmacy": "farmacia", "supermarket": "supermercado", "convenience": "almacén",
    "restaurant": "restaurante", "cafe": "café", "fast_food": "comida rápida",
    "bar": "bar", "pub": "bar", "ice_cream": "heladería", "bakery": "panadería",
    "butcher": "carnicería", "greengrocer": "verdulería", "hospital": "hospital",
    "clinic": "clínica", "doctors": "consultorio", "dentist": "dentista",
    "bank": "banco", "atm": "cajero", "fuel": "estación de servicio",
    "school": "escuela", "university": "universidad", "college": "instituto",
    "library": "biblioteca", "police": "comisaría", "post_office": "correo",
    "park": "parque", "station": "estación", "bus_station": "terminal de ómnibus",
    "hardware": "ferretería", "kiosk": "kiosco", "veterinary": "veterinaria",
    "cinema": "cine", "theatre": "teatro", "museum": "museo", "hotel": "hotel",
    "gym": "gimnasio", "fitness_centre": "gimnasio", "books": "librería",
    "clothes": "local de ropa", "mall": "shopping", "department_store": "tienda",
}  # fmt: skip


class OpenStreetMap:
    def __init__(self, bajar: Any = web.bajar_json, reloj: Any = time.monotonic) -> None:
        self._bajar = bajar
        self._reloj = reloj
        self._candado = threading.Lock()
        self._ultimo_pedido = -_ESPERA_ENTRE_PEDIDOS_S
        self._guardado: dict[tuple[Any, ...], tuple[float, Any]] = {}

    def buscar(
        self, texto: str, cerca_de: Punto | None = None, radio_km: float | None = None,
        limite: int = 5,
    ) -> list[Sitio]:  # fmt: skip
        """Los lugares que coinciden. Con `cerca_de`, prefiere los de alrededor;
        con `radio_km` además, sólo ésos."""
        parametros = {
            "q": texto.strip(), "format": "jsonv2", "limit": str(limite),
            "addressdetails": "1", "extratags": "1", "accept-language": "es",
        }  # fmt: skip
        if cerca_de is not None:
            grados = (radio_km or 20) / 111
            latitud, longitud = cerca_de
            parametros["viewbox"] = (
                f"{longitud - grados},{latitud + grados},{longitud + grados},{latitud - grados}"
            )
            parametros["bounded"] = "1" if radio_km else "0"
        datos = self._pedir(("buscar", *sorted(parametros.items())), NOMINATIM, parametros)
        return [s for item in datos or [] if (s := _sitio(item))]

    def ruta(self, desde: Punto, hasta: Punto, medio: str = "auto") -> Ruta | None:
        perfil = PERFILES.get(medio, "car")
        url = RUTAS.format(
            perfil=perfil,
            desde=f"{desde[1]:.6f},{desde[0]:.6f}",
            hasta=f"{hasta[1]:.6f},{hasta[0]:.6f}",
        )
        datos = self._pedir(("ruta", url), url, {"overview": "false"}, esperar=False)
        rutas = (datos or {}).get("routes") or []
        if (datos or {}).get("code") != "Ok" or not rutas:
            return None
        return Ruta(float(rutas[0]["distance"]), float(rutas[0]["duration"]))

    def _pedir(
        self, clave: tuple[Any, ...], url: str, parametros: dict[str, str], esperar: bool = True
    ) -> Any:
        ahora = self._reloj()
        guardado = self._guardado.get(clave)
        if guardado and ahora - guardado[0] < VIGENCIA_S:
            return guardado[1]
        with self._candado:
            if esperar:
                # Nominatim: no más de un pedido por segundo (sus reglas de uso).
                falta = self._ultimo_pedido + _ESPERA_ENTRE_PEDIDOS_S - self._reloj()
                if falta > 0:
                    time.sleep(falta)
                self._ultimo_pedido = self._reloj()
            try:
                datos = self._bajar(url, parametros)
            except web.SinConexion as error:
                raise SinMapa(f"No pude consultar OpenStreetMap ({error}).") from error
        self._guardado[clave] = (self._reloj(), datos)
        return datos


def _sitio(item: dict[str, Any]) -> Sitio | None:
    try:
        latitud, longitud = float(item["lat"]), float(item["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    direccion = item.get("address") or {}
    extras = item.get("extratags") or {}
    nombre = str(item.get("name") or "").strip()
    return Sitio(
        nombre=nombre or _calle(direccion) or str(item.get("display_name", "")).split(",")[0],
        direccion=_direccion_corta(direccion) or str(item.get("display_name", "")),
        punto=(latitud, longitud),
        tipo=_TIPOS.get(str(item.get("type") or ""), ""),
        horario=str(extras.get("opening_hours") or ""),
        telefono=str(extras.get("phone") or extras.get("contact:phone") or ""),
        web=str(extras.get("website") or extras.get("contact:website") or ""),
    )


def _calle(direccion: dict[str, Any]) -> str:
    calle = str(direccion.get("road") or direccion.get("pedestrian") or "")
    numero = str(direccion.get("house_number") or "")
    return f"{calle} {numero}".strip()


def _direccion_corta(direccion: dict[str, Any]) -> str:
    """«Avenida Corrientes 1234, San Nicolás, Buenos Aires»: lo que se dice,
    no la dirección entera con la provincia, el país y el código postal."""
    barrio = (
        direccion.get("suburb") or direccion.get("neighbourhood") or direccion.get("city_district")
    )
    ciudad = (
        direccion.get("city") or direccion.get("town") or direccion.get("village")
        or direccion.get("municipality") or direccion.get("state")
    )  # fmt: skip
    partes = [_calle(direccion), barrio, ciudad]
    if direccion.get("country_code") not in (None, "ar"):
        partes.append(direccion.get("country"))
    vistas: list[str] = []
    for parte in partes:
        if parte and str(parte) not in vistas:
            vistas.append(str(parte))
    return ", ".join(vistas)
