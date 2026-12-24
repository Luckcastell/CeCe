"""Todas las herramientas de Cece, agrupadas por tema.

Son más de cincuenta: dárselas todas juntas a un modelo de 4B lo confunde y le
llena el contexto (ver `core/cerebro/enrutador.py`, que elige cuáles ofrecer en
cada pedido). Acá sólo se arman y se agrupan.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from ce_ce.core.herramientas.agenda import Calendario, Tareas, herramientas_de_agenda
from ce_ce.core.herramientas.archivos import herramientas_de_archivos
from ce_ce.core.herramientas.base import Herramienta
from ce_ce.core.herramientas.calculos import herramientas_de_calculo
from ce_ce.core.herramientas.equipo import herramientas_del_equipo
from ce_ce.core.herramientas.internet import herramientas_de_internet, herramientas_del_navegador
from ce_ce.core.herramientas.listas import herramientas_de_listas
from ce_ce.core.herramientas.mapas import ServicioDeMapas, herramientas_de_mapas
from ce_ce.core.herramientas.memoria import herramientas_de_memoria
from ce_ce.core.herramientas.mensajes import Correo, herramientas_de_mensajes
from ce_ce.core.herramientas.nube import Nube, herramientas_de_la_nube
from ce_ce.core.herramientas.sistema import (
    ABRIR_APLICACION,
    CREAR_ARCHIVO,
    FECHA_Y_HORA,
    LEER_ARCHIVO,
    LISTAR_CARPETA,
    MOVER_A_PAPELERA,
)
from ce_ce.core.herramientas.terminal import herramientas_de_terminal
from ce_ce.core.herramientas.vigilar import herramientas_de_vigilancia
from ce_ce.core.memoria import Memoria
from ce_ce.core.vigilancia import Vigilancias

Abrir = Callable[[str], None]

# Qué tema tiene cada herramienta del equipo (el resto sale de su módulo).
_TEMAS_DEL_EQUIPO = {
    "ajustar_volumen": "sonido", "ajustar_brillo": "pantalla", "modo_oscuro": "pantalla",
    "no_molestar": "pantalla", "wifi": "redes", "bluetooth": "redes",
    "estado_de_la_red": "redes", "estado_del_equipo": "estado",
    "bloquear_pantalla": "energia", "suspender": "energia", "apagar_o_reiniciar": "energia",
    "leer_portapapeles": "portapapeles", "copiar_al_portapapeles": "portapapeles",
    "captura_de_pantalla": "pantalla", "aplicaciones_abiertas": "aplicaciones",
    "cerrar_aplicacion": "aplicaciones", "controlar_musica": "musica", "que_suena": "musica",
    "reproducir_en_spotify": "musica",
}  # fmt: skip


def por_tema(
    memoria: Memoria | None,
    vigilancias: Vigilancias | None,
    abrir: Abrir,
    internet: bool = True,
    terminal: bool = True,
    lectura_sin_contrasena: Callable[[], bool] = lambda: True,
    modificacion_sin_contrasena: Callable[[], bool] = lambda: False,
    tema_de_cece: Callable[[str], str] | None = None,
    nubes: Callable[[], Iterable[Nube]] | None = None,
    calendario: Calendario | None = None,
    tareas: Tareas | None = None,
    correo: Correo | None = None,
    mapas: ServicioDeMapas | None = None,
) -> dict[str, list[Herramienta]]:
    temas: dict[str, list[Herramienta]] = {
        "base": [FECHA_Y_HORA, LISTAR_CARPETA, ABRIR_APLICACION, CREAR_ARCHIVO, LEER_ARCHIVO,
                 MOVER_A_PAPELERA],
        "calculos": herramientas_de_calculo(),
        "archivos": herramientas_de_archivos(abrir),
        # Gmail manda por internet: con internet apagado, sólo dejar escrito.
        "mensajes": herramientas_de_mensajes(abrir, memoria, correo if internet else None),
        "navegador": herramientas_del_navegador(abrir),
    }  # fmt: skip
    for herramienta in herramientas_del_equipo(tema_de_cece=tema_de_cece):
        temas.setdefault(_TEMAS_DEL_EQUIPO[herramienta.nombre], []).append(herramienta)
    if memoria is not None:
        for herramienta in herramientas_de_memoria(memoria):
            tema = "recuerdos" if herramienta.nombre in ("recordar", "olvidar") else "recordatorios"
            temas.setdefault(tema, []).append(herramienta)
        temas["listas"] = herramientas_de_listas(memoria)
    if vigilancias is not None:
        temas["vigilar"] = herramientas_de_vigilancia(vigilancias)
    if internet:
        temas["internet"] = herramientas_de_internet()
        if nubes is not None:
            # La nube también es internet: con internet apagado, no hay.
            temas["nube"] = herramientas_de_la_nube(nubes, abrir)
        # Google Calendar y Tasks: también internet.
        agenda = herramientas_de_agenda(calendario, None)
        if agenda:
            temas["calendario"] = agenda
        pendientes = herramientas_de_agenda(None, tareas)
        if pendientes:
            temas["tareas"] = pendientes
        # Mapas (29/09/2026): OpenStreetMap, y Google Maps en el navegador.
        if mapas is not None:
            temas["mapas"] = herramientas_de_mapas(mapas, memoria, abrir)
    if terminal:
        temas["terminal"] = herramientas_de_terminal(
            lectura_sin_contrasena, modificacion_sin_contrasena
        )
    return temas
