"""Mapas (29/09/2026): los horarios de OSM, los lugares guardados, el cliente
de OpenStreetMap y las herramientas, con servicios de mentira."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from ce_ce.core.cerebro.enrutador import PALABRAS
from ce_ce.core.cerebro.normalizar import normalizar
from ce_ce.core.herramientas import horarios
from ce_ce.core.herramientas.base import Herramienta
from ce_ce.core.herramientas.internet import herramientas_de_internet
from ce_ce.core.herramientas.mapas import (
    Punto,
    Ruta,
    Sitio,
    decir_distancia,
    decir_tiempo,
    distancia_km,
    enlace_de_ruta,
    herramientas_de_mapas,
    medio_de,
)
from ce_ce.core.memoria import Memoria
from ce_ce.sysint.osm import OpenStreetMap

LUNES_10 = datetime(2026, 9, 28, 10, 0)
CASA: Punto = (-34.6037, -58.3816)
OBELISCO = Sitio("Obelisco", "Avenida 9 de Julio, San Nicolás, Buenos Aires", (-34.6037, -58.3816))
FARMACIA_CERCA = Sitio("Farmacia Sol", "Corrientes 1500, San Nicolás, Buenos Aires",
                       (-34.6040, -58.3870), "farmacia", "Mo-Fr 09:00-20:00; Sa 09:00-13:00",
                       "011 4444-5555")  # fmt: skip
FARMACIA_LEJOS = Sitio("Farmacia Luna", "Cabildo 2000, Belgrano, Buenos Aires",
                       (-34.5600, -58.4560), "farmacia")  # fmt: skip


class MapaDeMentira:
    def __init__(self) -> None:
        self.busquedas: list[tuple[str, Punto | None, float | None]] = []
        self.rutas: list[tuple[Punto, Punto, str]] = []

    def buscar(
        self, texto: str, cerca_de: Punto | None = None, radio_km: float | None = None,
        limite: int = 5,
    ) -> list[Sitio]:  # fmt: skip
        self.busquedas.append((texto, cerca_de, radio_km))
        t = texto.casefold()
        if "farmacia" in t:
            if radio_km is not None:
                return [FARMACIA_CERCA]
            return [FARMACIA_LEJOS, FARMACIA_CERCA]
        if "obelisco" in t or "corrientes" in t or "florida" in t:
            return [OBELISCO]
        return []

    def ruta(self, desde: Punto, hasta: Punto, medio: str = "auto") -> Ruta | None:
        self.rutas.append((desde, hasta, medio))
        return Ruta(5300.0, 570.0 if medio == "auto" else 3850.0)


def armar(
    tmp_path: Path, con_casa: bool = True
) -> tuple[dict[str, Herramienta], MapaDeMentira, Memoria, list[str]]:
    memoria = Memoria(tmp_path / "m.db")
    if con_casa:
        memoria.guardar_lugar("Casa", "Av. Corrientes 1234, San Nicolás", *CASA)
    mapa = MapaDeMentira()
    abiertas: list[str] = []
    hs = herramientas_de_mapas(mapa, memoria, abiertas.append, reloj=lambda: LUNES_10)
    return {h.nombre: h for h in hs}, mapa, memoria, abiertas


def pedir(h: Herramienta, dicho: str, **argumentos: Any) -> str:
    """Como el agente: ajustar con lo dicho, comprobar y ejecutar."""
    if h.ajustar is not None:
        argumentos = h.ajustar(argumentos, normalizar(dicho))
    problema = h.comprobar(**argumentos) if h.comprobar is not None else None
    return problema or h.ejecutar(**argumentos)


# --- Los horarios de OSM -------------------------------------------------------


def test_los_horarios_de_osm_se_dicen_como_aca() -> None:
    texto = "Mo-Fr 09:00-13:00, 16:00-20:00; Sa 09:00-13:00; Su off; PH off"
    horario = horarios.leer(texto)
    assert horario is not None
    assert horario.decir() == (
        "de lunes a viernes de 9 a 13 y de 16 a 20; sábados de 9 a 13; domingos, cerrado; "
        "feriados, cerrado"
    )
    assert horario.abierto(LUNES_10)
    assert horario.proximo_cambio(LUNES_10) == "cierra a las 13"
    assert horario.proximo_cambio(datetime(2026, 9, 28, 14, 0)) == "abre hoy a las 16"
    assert horario.proximo_cambio(datetime(2026, 10, 3, 15, 0)) == "abre el lunes a las 9"


def test_pasar_la_medianoche_y_24_7() -> None:
    noche = horarios.leer("Mo-Su 20:00-02:00")
    assert noche is not None
    assert noche.abierto(datetime(2026, 10, 4, 1, 0))  # domingo a la 1: sigue lo del sábado
    assert noche.proximo_cambio(datetime(2026, 10, 4, 1, 0)) == "cierra a las 2"
    siempre = horarios.leer("24/7")
    assert siempre is not None and siempre.abierto(LUNES_10)
    assert siempre.decir() == "abre las 24 horas, todos los días"


@pytest.mark.parametrize("texto", ["Jan-Mar Mo-Fr 09:00-12:00", "Mo-Fr 09:00-18:00; SH off",
                                   "Mo-Fr sunrise-sunset", "Mo-Fr", ""])  # fmt: skip
def test_lo_que_no_se_entiende_no_se_adivina(texto: str) -> None:
    assert horarios.leer(texto) is None
    if texto:
        assert "sin traducir" in horarios.estado(texto, LUNES_10)


# --- Los lugares guardados -----------------------------------------------------


def test_los_lugares_guardados(tmp_path: Path) -> None:
    memoria = Memoria(tmp_path / "m.db")
    casa = memoria.guardar_lugar("Casa", "Corrientes 1234", *CASA)
    trabajo = memoria.guardar_lugar("el trabajo", "Florida 100", -34.60, -58.37)
    assert casa.predeterminado and not trabajo.predeterminado  # el primero
    assert memoria.lugar("mi casa") == casa and memoria.lugar("Trabajo") == trabajo
    with pytest.raises(ValueError):
        memoria.guardar_lugar("CASA", "otra", 0, 0)  # nunca pisa
    memoria.predeterminar_lugar(trabajo.numero)
    assert memoria.lugar_predeterminado().nombre == "el trabajo"  # type: ignore[union-attr]
    memoria.borrar_lugar(trabajo.numero)
    # Borrado el predeterminado, pasa a serlo el que queda.
    assert memoria.lugar_predeterminado().nombre == "Casa"  # type: ignore[union-attr]


# --- El cliente de OpenStreetMap -----------------------------------------------


def test_openstreetmap_busca_arma_la_direccion_y_guarda_lo_consultado() -> None:
    pedidos: list[tuple[str, dict[str, str]]] = []

    def bajar(url: str, parametros: dict[str, str]) -> Any:
        pedidos.append((url, parametros))
        if "nominatim" in url:
            return [{
                "lat": "-34.604", "lon": "-58.387", "name": "Farmacia Sol", "type": "pharmacy",
                "display_name": "Farmacia Sol, Corrientes, ...",
                "address": {"road": "Avenida Corrientes", "house_number": "1500",
                            "suburb": "San Nicolás", "city": "Buenos Aires",
                            "country_code": "ar", "country": "Argentina"},
                "extratags": {"opening_hours": "Mo-Fr 09:00-20:00", "contact:phone": "4444"},
            }]  # fmt: skip
        return {"code": "Ok", "routes": [{"distance": 5293.8, "duration": 569.6}]}

    reloj = iter(range(0, 10**6, 10))  # cada lectura, 10 s después: nunca espera
    osm = OpenStreetMap(bajar=bajar, reloj=lambda: next(reloj))
    sitios = osm.buscar("farmacia", CASA, 5)
    esperado = Sitio("Farmacia Sol", "Avenida Corrientes 1500, San Nicolás, Buenos Aires",
                     (-34.604, -58.387), "farmacia", "Mo-Fr 09:00-20:00", "4444")  # fmt: skip
    assert sitios == [esperado]
    url, parametros = pedidos[0]
    assert parametros["bounded"] == "1" and parametros["accept-language"] == "es"
    assert parametros["extratags"] == "1" and "viewbox" in parametros
    osm.buscar("farmacia", CASA, 5)
    assert len(pedidos) == 1  # lo consultado no se vuelve a pedir
    ruta = osm.ruta(CASA, (-34.5875, -58.4173), "a pie")
    assert ruta == Ruta(5293.8, 569.6)
    assert "routed-foot" in pedidos[-1][0] and "-58.381600,-34.603700;" in pedidos[-1][0]


# --- Las herramientas ------------------------------------------------------------


def test_como_llego_desde_casa_sin_trafico(tmp_path: Path) -> None:
    hs, mapa, _, _ = armar(tmp_path)
    respuesta = pedir(hs["como_llego"], "¿cómo llego al Obelisco?", destino="el Obelisco")
    assert respuesta.startswith("Desde Casa hasta Obelisco")
    assert "5,3 km, unos 10 minutos en auto, sin contar el tráfico" in respuesta
    assert mapa.rutas[0][0] == CASA


def test_caminando_y_desde_otro_lugar_guardado(tmp_path: Path) -> None:
    hs, mapa, memoria, _ = armar(tmp_path)
    memoria.guardar_lugar("Trabajo", "Florida 100", -34.60, -58.37)
    respuesta = pedir(hs["como_llego"], "cuánto tardo caminando del trabajo al Obelisco",
                      destino="Obelisco", desde="el trabajo")  # fmt: skip
    assert "caminando" in respuesta and "sin contar el tráfico" not in respuesta
    assert mapa.rutas[-1] == ((-34.60, -58.37), OBELISCO.punto, "a pie")


def test_en_colectivo_abre_google_maps(tmp_path: Path) -> None:
    hs, mapa, _, abiertas = armar(tmp_path)
    respuesta = pedir(hs["como_llego"], "¿cómo llego en colectivo al Obelisco?", destino="Obelisco")
    assert "transporte público" in respuesta and not mapa.rutas
    assert "travelmode=transit" in abiertas[0]


def test_sin_lugar_predeterminado_pregunta_desde_donde(tmp_path: Path) -> None:
    hs, mapa, _, _ = armar(tmp_path, con_casa=False)
    respuesta = pedir(hs["como_llego"], "¿cómo llego al Obelisco?", destino="Obelisco")
    assert "desde dónde" in respuesta and not mapa.rutas


def test_el_trafico_se_ve_en_google_maps(tmp_path: Path) -> None:
    hs, _, _, abiertas = armar(tmp_path)
    respuesta = pedir(hs["cuanto_tardo_ahora"], "¿cuánto tardo con el tráfico al Obelisco?",
                      destino="Obelisco")  # fmt: skip
    assert "Sin tráfico serían unos 10 minutos" in respuesta and "no lo tengo" in respuesta
    assert abiertas[0].startswith("https://www.google.com/maps/dir/")


def test_una_farmacia_cerca_es_la_mas_cercana(tmp_path: Path) -> None:
    hs, mapa, _, _ = armar(tmp_path)
    respuesta = pedir(hs["donde_queda"], "¿hay una farmacia cerca?", lugar="farmacia")
    # «Farmacia Sol», no «Farmacia Sol (farmacia)»: el tipo no se repite.
    assert respuesta.startswith("Encontré en OpenStreetMap: Farmacia Sol: Corrientes 1500")
    assert "de Casa, en línea recta" in respuesta
    assert mapa.busquedas[0] == ("farmacia", CASA, 0.7)  # primero, bien cerca


def test_horario_y_telefono_de_un_comercio(tmp_path: Path) -> None:
    hs, _, _, _ = armar(tmp_path)
    respuesta = pedir(hs["datos_de_un_lugar"], "¿a qué hora cierra la farmacia?",
                      lugar="la farmacia")  # fmt: skip
    assert "Ahora está abierto (cierra a las 20)" in respuesta
    assert "Teléfono: 011 4444-5555" in respuesta and "no tiene cargado" not in respuesta


def test_lo_que_osm_no_tiene_se_ofrece_en_google_maps(tmp_path: Path) -> None:
    hs, _, _, _ = armar(tmp_path)
    respuesta = pedir(hs["datos_de_un_lugar"], "¿a qué hora abre el Obelisco?", lugar="Obelisco")
    assert "no tiene cargado el horario ni el teléfono" in respuesta
    assert "abrir_en_el_mapa" in respuesta


def test_guardar_un_lugar_sin_inventar_la_direccion(tmp_path: Path) -> None:
    hs, _, memoria, _ = armar(tmp_path)
    h = hs["guardar_lugar"]
    assert not h.destructiva
    respuesta = pedir(h, "guardá Florida 100 como el trabajo", nombre="trabajo",
                      direccion="Florida 100")  # fmt: skip
    assert respuesta.startswith("Guardé «trabajo»") and memoria.lugar("trabajo") is not None
    # Una dirección que no dijo, no.
    respuesta = pedir(h, "guardá la facultad", nombre="facultad", direccion="Corrientes 2038")
    assert "no dijo la dirección" in respuesta and memoria.lugar("facultad") is None
    # Nunca pisa.
    assert "Ya hay un lugar" in pedir(h, "guardá Florida 200 como casa", nombre="casa",
                                     direccion="Florida 200")  # fmt: skip


def test_borrar_un_lugar_pide_la_contrasena_con_la_direccion(tmp_path: Path) -> None:
    hs, _, memoria, _ = armar(tmp_path)
    h = hs["borrar_lugar"]
    assert h.destructiva
    assert h.describir_accion({"nombre": "mi casa"}) == (
        "Borrar el lugar guardado «Casa» (Av. Corrientes 1234, San Nicolás)"
    )
    assert h.comprobar is not None and "No hay un lugar guardado" in (
        h.comprobar(nombre="la oficina") or ""
    )
    h.ejecutar(nombre="casa")
    assert memoria.lugares() == []


def test_los_pedidos_llegan_a_mapas_y_no_a_la_web(tmp_path: Path) -> None:
    import re

    hs, _, _, _ = armar(tmp_path)

    def cuales(dicho: str) -> set[str]:
        return {n for n, h in hs.items() if h.la_piden(normalizar(dicho))}

    assert cuales("¿Dónde queda el Obelisco?") == {"donde_queda"}
    assert cuales("¿cómo llego a la facultad?") == {"como_llego"}
    assert cuales("¿cuánto tardo caminando al trabajo?") == {"como_llego"}
    assert cuales("¿cuánto tardo con el tráfico al centro?") == {"cuanto_tardo_ahora"}
    assert cuales("¿a qué hora cierra la farmacia?") == {"datos_de_un_lugar"}
    assert cuales("mostrame el Obelisco en el mapa") == {"abrir_en_el_mapa"}
    assert cuales("guardá Florida 100 como el trabajo") == {"guardar_lugar"}
    web = {h.nombre: h for h in herramientas_de_internet()}["buscar_en_la_web"]
    assert not web.la_piden(normalizar("¿Dónde queda el Obelisco?"))
    for dicho in ("¿Dónde queda el Obelisco?", "cuanto tardo en bici a casa",
                  "¿está abierta la farmacia?"):  # fmt: skip
        assert re.search(PALABRAS["mapas"], normalizar(dicho))
    assert not re.search(PALABRAS["internet"], normalizar("¿Dónde queda el Obelisco?"))


def test_como_se_dice() -> None:
    assert decir_distancia(0.25) == "250 metros" and decir_distancia(5.29) == "5,3 km"
    assert decir_tiempo(569.6) == "unos 9 minutos"
    assert decir_tiempo(5520) == "alrededor de 1 hora y 30 minutos"
    assert decir_tiempo(7200) == "alrededor de 2 horas"
    assert medio_de("voy caminando") == "a pie" and medio_de("en el bondi") == "transporte público"
    assert round(distancia_km(CASA, (-34.5875, -58.4173)), 1) == 3.7
    assert "origin=-34.603700%2C-58.381600" in enlace_de_ruta(CASA, "Obelisco")


def test_a_que_hora_cierra_no_es_cerrar_una_aplicacion() -> None:
    """`normalizar` lleva «cierra» a «cerrá»: el agente insistía con cerrar una
    aplicación y el modelo prometía cerrarla (3 de 3, 29/09/2026)."""
    from ce_ce.core.herramientas.equipo import herramientas_del_equipo

    cerrar = {h.nombre: h for h in herramientas_del_equipo()}["cerrar_aplicacion"]
    assert not cerrar.la_piden(normalizar("¿A qué hora cierra la farmacia?"))
    assert not cerrar.la_piden(normalizar("¿hasta qué hora cierra el super?"))
    assert cerrar.la_piden(normalizar("cierra Spotify"))


def test_se_anota_lo_que_habria_resuelto_google_sin_nombres(tmp_path: Path) -> None:
    """Fase 2 (30/09/2026): para decidir si vale Google Maps."""
    from ce_ce.core.herramientas.mapas import resumen_de_uso

    hs, _, memoria, _ = armar(tmp_path)
    pedir(hs["datos_de_un_lugar"], "¿a qué hora cierra la farmacia?", lugar="farmacia")
    pedir(hs["datos_de_un_lugar"], "¿a qué hora abre el Obelisco?", lugar="Obelisco")
    pedir(hs["cuanto_tardo_ahora"], "¿con el tráfico?", destino="Obelisco")
    pedir(hs["como_llego"], "en colectivo al Obelisco", destino="Obelisco")
    pedir(hs["donde_queda"], "¿dónde queda Narnia?", lugar="Narnia")
    filas = memoria.uso_de_mapas(datetime(2000, 1, 1))
    assert filas == [
        ("datos", "farmacia", ""), ("datos", "", "horario,teléfono"), ("trafico", "", ""),
        ("transporte", "", ""), ("no_encontrado", "", ""),
    ]  # fmt: skip
    # Ni el nombre ni la dirección quedan anotados.
    assert not any("Obelisco" in c or "Farmacia Sol" in c for f in filas for c in f)
    assert resumen_de_uso(filas) == (
        "5 pedidos de mapas; 2 de horarios o teléfonos: sin horario 1, sin teléfono 1; "
        "1 de tráfico; 1 en transporte público; 1 lugares no encontrados; "
        "Google habría servido en 4."
    )
    assert resumen_de_uso([]) == ""


def test_lo_generico_se_busca_por_cercania_y_lo_propio_por_nombre() -> None:
    """Nominatim no devuelve los más cercanos: con 5 resultados en 5 km, la
    farmacia «más cercana» quedaba a 1,5 km habiendo una a 230 m (30/09/2026)."""
    from ce_ce.core.herramientas.mapas import ordenar, tipo_generico

    assert tipo_generico("alguna farmacia cerca") == "farmacia"
    assert tipo_generico("el súper de a la vuelta") == "supermercado"
    assert tipo_generico("supermercados") == "supermercado"
    assert tipo_generico("una estación de servicio") == "estación de servicio"
    assert tipo_generico("Farmacia Sol") == ""  # un nombre propio
    assert tipo_generico("Museo Nacional de Bellas Artes") == ""
    # Nombre propio: lo que tiene sus palabras gana, en el orden de OSM
    # («museo de bellas artes» es el Nacional, no el de más cerca).
    quinquela = Sitio("Museo de Bellas Artes Benito Quinquela Martín", "La Boca", (-34.64, -58.36))
    nacional = Sitio("Museo Nacional de Bellas Artes", "Recoleta", (-34.58, -58.39))
    otro = Sitio("Bellas Artes Café", "Caballito", (-34.61, -58.43))
    assert ordenar([otro, nacional, quinquela], "museo de bellas artes", CASA)[:2] == [
        nacional, quinquela,
    ]  # fmt: skip
    # Uno lejos que se llama igual va después de los cercanos (era el de Salta).
    salta = Sitio("Museo de Bellas Artes", "Salta", (-24.79, -65.41))
    assert ordenar([salta, nacional], "museo de bellas artes", CASA)[0] == nacional
    # Si no hay nada cerca, lo lejano igual aparece.
    torre = Sitio("Torre Eiffel", "París, Francia", (48.86, 2.29))
    assert ordenar([torre], "Torre Eiffel", CASA) == [torre]


def test_una_farmacia_cerca_busca_muchas_en_radios_que_crecen(tmp_path: Path) -> None:
    class SoloLejos(MapaDeMentira):
        def buscar(self, texto: str, cerca_de: Punto | None = None,
                   radio_km: float | None = None, limite: int = 5) -> list[Sitio]:  # fmt: skip
            self.busquedas.append((texto, cerca_de, radio_km))
            return [FARMACIA_LEJOS] if radio_km == 10.0 else []

    memoria = Memoria(tmp_path / "m.db")
    memoria.guardar_lugar("Casa", "Av. Corrientes 1234", *CASA)
    mapa = SoloLejos()
    hs = {h.nombre: h for h in herramientas_de_mapas(mapa, memoria, lambda _u: None)}
    assert "Farmacia Luna" in hs["donde_queda"].ejecutar(lugar="alguna farmacia cerca")
    assert [b[2] for b in mapa.busquedas] == [0.7, 2.0, 10.0]


def test_google_maps_recibe_la_direccion_escrita(tmp_path: Path) -> None:
    """Con las coordenadas, Google elegía el comercio de ese punto («Oi2
    S.R.L.») o el número de al lado (848 por 850) (30/09/2026)."""
    hs, _, memoria, abiertas = armar(tmp_path)
    memoria.guardar_lugar("Trabajo", "Pedernera 850, Flores, Buenos Aires", -34.63, -58.46)
    pedir(hs["como_llego"], "¿cómo llego en colectivo al trabajo?", destino="el trabajo")
    assert "origin=Av.+Corrientes+1234" in abiertas[-1]
    assert "destination=Pedernera+850%2C+Flores" in abiertas[-1]


def test_el_tiempo_en_auto_avisa_que_el_real_puede_ser_el_doble(tmp_path: Path) -> None:
    hs, _, _, _ = armar(tmp_path)
    respuesta = pedir(hs["como_llego"], "¿cómo llego al Obelisco?", destino="Obelisco")
    assert "a veces el doble" in respuesta
    caminando = pedir(hs["como_llego"], "¿y caminando?", destino="Obelisco", medio="a pie")
    assert "el doble" not in caminando
