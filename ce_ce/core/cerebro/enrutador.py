"""Qué herramientas se le ofrecen al modelo en cada pedido.

Son más de cincuenta, y todas juntas ocupan 5.709 tokens de un contexto de
8.192 (medido el 23/09/2026): no quedaba lugar para la charla, y un modelo de
4B con tantas opciones se equivoca más (con sólo 7 nuevas ya se había
confundido el caso del mail, en la Fase 6).

Así que se ofrecen:

- **las fijas** (fecha, archivos básicos, cuentas, memoria, recordatorios), que
  van siempre y **primero**: Ollama reusa lo que ya leyó del prompt, y un
  principio que no cambia es un principio que no se vuelve a leer;
- **las del tema** que nombra el pedido («volumen», «clima», «carpeta»…), y las
  de cualquier herramienta cuyos disparadores coincidan;
- **las de los temas recientes**: «¿y mañana?» después del clima sigue siendo
  clima;
- y si el pedido no encaja en nada, **la terminal y la búsqueda web**, que
  cubren lo que no tiene herramienta propia.

Todo por palabras, en código: es instantáneo y se puede probar.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from ce_ce.core.cerebro.normalizar import normalizar
from ce_ce.core.herramientas.base import Herramienta
from ce_ce.core.herramientas.registro import Registro

FIJOS = ("base", "calculos", "recuerdos", "recordatorios")
# Cuando nada coincide: lo que cubre lo desconocido.
COMODINES = ("internet", "terminal")
# Cuántos pedidos atrás se recuerdan los temas.
PEDIDOS_RECORDADOS = 2

PALABRAS: dict[str, str] = {
    "archivos": r"archivo|carpeta|documento|foto|imagen|pdf|descargas|escritorio|papelera"
    r"|\bcopia|\bmove|\bmueve|renombr|restaur|donde (esta|quedo|guarde)",
    "mensajes": r"\b(g|e)?mail\b|correo|whats ?app|wasap|mensaje (a|para)|mandale|escribile"
    r"|contacto|agenda|telefono|\bcelu(lar)?\b|\bnumero (a|al|de|del|nuevo)\b",
    "navegador": r"pagina|\bweb\b|sitio|\blink\b|\burl\b|claude|youtube|navegador|\.com\b|\.ar\b",
    "sonido": r"volumen|silenci|\bmute|sonido|mas fuerte|mas bajo|no se escucha",
    "pantalla": r"brillo|pantalla|modo (oscuro|claro|noche)|tema (oscuro|claro|del sistema)"
    r"|tus colores|apariencia|no molestar"
    r"|notificacion|captura|screenshot",
    "redes": r"wi-?fi|\bred\b|bluetooth|conectad|conexion|\bip\b|internet anda",
    "estado": r"bateria|\bcpu\b|procesador|\bram\b|memoria (ram|libre|usada)|disco|espacio"
    r"|temperatura de la|calienta|lenta|como (esta|anda) la (compu|computadora|maquina)",
    "energia": r"\bapaga|reinicia|suspend|bloquea|cerra(r)? (la )?sesion|hibern",
    "portapapeles": r"portapapeles|copie|copiado|\bpega|lo que tengo copiado",
    "aplicaciones": r"\bcerra|abiert[ao]s|programas|aplicaciones|ventanas",
    # «El tema» es una canción, salvo el de los colores («el tema del sistema»).
    "musica": r"musica|cancion|\btema\b(?! (del sistema|oscuro|claro))|spotify|pausa|siguiente"
    r"|anterior|reproduc|suena|sonando"
    r"|playlist|album|artista|disco de|pone(me)? algo de|quiero escuchar|pone(me)? (un tema|una"
    r" cancion|musica)",
    "listas": r"\blista|compras|pendientes|super(mercado)?\b",
    "nube": r"\bone ?drive\b|\bdrive\b|\bnube\b",
    # Mapas (29/09/2026): OpenStreetMap, y Google Maps en el navegador.
    "mapas": r"\bdonde queda|\bcomo (llego|voy|ir|se llega)\b|cuanto (tardo|tarda|demoro|se tarda)"
    r"|distancia|\bruta\b|\bmapa|google maps|trafico"
    r"|(a|hasta) que hora (abre|abri|cierra|cerra|atiende)|esta abiert[oa]|horarios? de"
    r"|\bcerca\b|\blejos\b|kilometros|\bkm\b|mis lugares"
    r"|lugares guardados|\bdireccion\b|caminando|en bici|en colectivo|en subte",
    # «Agenda» sola es la de contactos (mensajes): acá, «agendame» y lo demás.
    "calendario": r"\bagenda(me|lo|la)\b|calendario|\bevento|reunion|\bturno\b"
    r"|que tengo (hoy|manana|pasado|el|esta|este|para)|mi agenda de",
    "tareas": r"\btareas?\b|google tasks",
    "vigilar": r"avisame cuando|cuando termine|descarga",
    "internet": r"clima|tiempo (hace|va a hacer)|llover|llueve|pronostico|dolar|cotizacion"
    r"|busca(me)? (en internet|en la web|en google|online)|internet|wikipedia|google"
    r"|quien (es|fue|era)|que (es|significa) (un|una|el|la)|noticias|resumi|\blee(me)? la"
    r"|precio|cuanto (sale|cuesta)|resultado del partido"
    # La hora de otro lugar y las preguntas de conocimiento («¿qué tan grande
    # es la torre Eiffel?»): el modelo las contestaba de memoria, o decía que
    # no existían (24/09/2026).
    r"|hora (es )?en\b|horario de|cuanto mide|que tan (grande|alto|lejos|largo|viejo)"
    r"|donde esta ubicad|capital de|definicion|significado|quien (invento|escribio"
    r"|gano|descubrio)|cuando (fue|nacio|murio|se (creo|construyo|fundo))|historia de",
    "terminal": r"comando|terminal|consola|instalad|version de|paquete|proceso|servicio"
    r"|kernel|ejecuta|\bgit\b|\bapt\b|\bsnap\b|sistema operativo|ubuntu",
    "recordatorios": r"recorda|avisa|alarma|en \d+ (minutos|segundos|horas)|a las \d",
    "calculos": r"cuanto (es|da|son)|calcula|porcentaje|% de|dividido|multiplicado|faltan|dias",
}


class Enrutador:
    def __init__(self, temas: dict[str, list[Herramienta]]) -> None:
        self._temas = temas
        self._tema_de = {h.nombre: tema for tema, hs in temas.items() for h in hs}
        self._palabras = {t: re.compile(p) for t, p in PALABRAS.items() if t in temas}

    def registro(self) -> Registro:
        """Todas: el agente ejecuta cualquiera que el modelo pida, ofrecida o no."""
        return Registro(h for hs in self._temas.values() for h in hs)

    def fijas(self) -> list[Herramienta]:
        return [h for tema in FIJOS for h in self._temas.get(tema, [])]

    def tema_de(self, herramienta: str) -> str:
        return self._tema_de.get(herramienta, "")

    def temas_del_pedido(self, texto: str) -> set[str]:
        """Los temas que el pedido nombra (sin contar los fijos)."""
        # En voseo y con el vocabulario corregido: «cierra» y «whastapp» también.
        plano = normalizar(texto)
        temas = {t for t, patron in self._palabras.items() if patron.search(plano)}
        for tema, herramientas in self._temas.items():
            if any(h.la_piden(plano) for h in herramientas):
                temas.add(tema)
        return temas - set(FIJOS)

    def elegir(self, texto: str, recientes: Iterable[str] = ()) -> list[Herramienta]:
        pedidos = self.temas_del_pedido(texto) | set(recientes)
        if not self.temas_del_pedido(texto):
            pedidos |= set(COMODINES)
        elegidas: list[Herramienta] = []
        # Orden estable: las fijas primero y siempre iguales; después, las demás
        # en el orden en que se armaron los temas.
        for tema in (*FIJOS, *(t for t in self._temas if t not in FIJOS)):
            if tema in FIJOS or tema in pedidos:
                elegidas.extend(self._temas.get(tema, []))
        return elegidas
