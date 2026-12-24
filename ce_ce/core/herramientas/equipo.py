"""Las herramientas de la computadora (funciones nuevas, 23/09/2026).

Contraseña, como decidió el usuario, sólo para lo irreversible o peligroso:
apagar, reiniciar, cerrar la sesión y cerrar una aplicación (se puede perder lo
que no se guardó). Volumen, brillo, modo oscuro, no molestar, Wi-Fi,
Bluetooth, bloquear o suspender se deshacen solos o no rompen nada.

Las funciones del sistema llegan por parámetro (`equipo`, `musica`) para
probar las herramientas sin tocar la computadora.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import Any

from ce_ce.core.cerebro.normalizar import plano
from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.sysint import equipo as equipo_real
from ce_ce.sysint import musica as musica_real
from ce_ce.sysint import spotify

_ACCIONES_DE_ENERGIA = {
    "apagar": "Apagar la computadora",
    "reiniciar": "Reiniciar la computadora",
    "cerrar_sesion": "Cerrar la sesión",
}
_ACCIONES_DE_MUSICA = {
    "pausar": "pause",
    "seguir": "play",
    "reproducir": "play",
    "alternar": "playpause",
    "siguiente": "next",
    "anterior": "previous",
    "parar": "stop",
}


def carpeta_de_capturas() -> Path:
    for nombre in ("Imágenes", "Pictures"):
        if (Path.home() / nombre).is_dir():
            return Path.home() / nombre / "Capturas de pantalla"
    return Path.home() / "Capturas de pantalla"


# A quién se refiere un pedido de tema, en minúsculas, sin tildes y en voseo
# (`normalizar`). «Cece» al principio es llamarla, no «el tema de Cece».
_DE_LA_COMPUTADORA = re.compile(
    r"\b(compu|computadora|pc|notebook|laptop|maquina|escritorio|ubuntu|gnome|todo|toda"
    r"|sistema operativo|pantalla)\b"
)
_DE_CECE = re.compile(
    r"\b(ponete|pasate|cambiate|tu|tus|tuyo|tuya|tuyos|vos|ventana|cece|aca|esta app"
    r"|la app|este programa)\b"
)


def _de_quien_es_el_tema(argumentos: dict[str, Any], pedido: str) -> dict[str, Any]:
    """Que `de` salga del pedido, no de la imaginación del modelo: con «poné el
    modo oscuro» qwen3:4b elegía «computadora» (0 de 3 preguntaba, 25/09/2026).

    - «El del sistema» sólo puede ser de Cece: la computadora es claro u oscuro.
    - Si el pedido no nombra lo que el modelo eligió, `de` queda vacío: la
      herramienta no cambia nada y pide preguntar.
    """
    tema, de = plano(str(argumentos.get("tema", ""))), plano(str(argumentos.get("de", "")))
    sin_vocativo = re.sub(r"(^|\n)\s*cece\b[\s,.:]*", r"\1", pedido)
    # «Seguí el tema del sistema»: qwen3:4b pasaba tema=claro (25/09/2026).
    if re.search(r"\bdel sistema\b", pedido) and not re.search(r"\b(oscuro|claro)", pedido):
        tema = "sistema"
    if tema == "sistema":
        # Sólo Cece puede seguir al sistema: no hace falta que el pedido la nombre.
        if not _DE_LA_COMPUTADORA.search(sin_vocativo):
            de = "cece"
    elif de == "computadora" and not _DE_LA_COMPUTADORA.search(sin_vocativo):
        de = ""
    elif de == "cece" and not _DE_CECE.search(sin_vocativo):
        de = ""
    return {**argumentos, "tema": tema, "de": de}


def herramientas_del_equipo(
    equipo: ModuleType | Any = equipo_real,
    musica: ModuleType | Any = musica_real,
    tema_de_cece: Callable[[str], str] | None = None,
) -> list[Herramienta]:
    """`tema_de_cece`: cambia los colores de la ventana de Cece (lo da la
    ventana; la consola no tiene)."""
    Error = equipo.ErrorDelEquipo

    def _intentar(funcion: Any) -> Any:
        def envuelta(**argumentos: Any) -> str:
            try:
                return str(funcion(**argumentos))
            except Error as motivo:
                return f"No se pudo: {motivo}"

        return envuelta

    # --- Sonido, pantalla y apariencia -------------------------------------------------

    def ajustar_volumen(
        nivel: int | None = None, cambio: int | None = None, silenciar: bool | None = None
    ) -> str:
        if silenciar is not None and nivel is None and cambio is None:
            equipo.silenciar(silenciar)
            return "Silencié el sonido." if silenciar else "Volví a activar el sonido."
        actual, _silenciado = equipo.volumen()
        if nivel is None and cambio is None:
            return f"El volumen está al {actual} %."
        destino = nivel if nivel is not None else actual + (cambio or 0)
        return f"Volumen al {equipo.fijar_volumen(destino)} %."

    def ajustar_brillo(nivel: int | None = None, cambio: int | None = None) -> str:
        actual = equipo.brillo()
        if nivel is None and cambio is None:
            return f"El brillo está al {actual} %."
        destino = nivel if nivel is not None else actual + (cambio or 0)
        return f"Brillo al {equipo.fijar_brillo(destino)} %."

    def modo_oscuro(tema: str, de: str = "") -> str:
        """El de toda la computadora o el de Cece. Si el pedido no dice cuál,
        no se cambia nada: se pregunta (pedido del usuario, 25/09/2026)."""
        tema, de = plano(tema).strip(), plano(de).strip()
        if de not in ("computadora", "cece"):
            # Con «preguntale cuál», qwen3:4b repetía la instrucción («Preguntale si
            # quiere…», 25/09/2026): se le da la pregunta, en primera persona.
            en = tema if tema in ("oscuro", "claro") else "oscuro"
            return (
                "No cambié nada: no se sabe de cuál. Decile exactamente esto: "
                f"«¿Pongo en modo {en} toda la computadora, o sólo a mí?»"
            )
        if tema not in ("oscuro", "claro", "sistema"):
            return "El tema tiene que ser oscuro, claro o sistema."
        if de == "cece":
            if tema_de_cece is None:
                return "El tema de Cece sólo se cambia con la ventana abierta."
            return tema_de_cece(tema)
        if tema == "sistema":
            return "La computadora no tiene «el del sistema»: es claro u oscuro."
        equipo.fijar_modo_oscuro(tema == "oscuro")
        return f"Puse toda la computadora en modo {tema}."

    def no_molestar(activar: bool) -> str:
        equipo.fijar_no_molestar(activar)
        return (
            "Activé «no molestar»: no aparecen notificaciones."
            if activar
            else "Desactivé «no molestar»."
        )

    # --- Redes -------------------------------------------------------------------------

    def wifi(prender: bool) -> str:
        equipo.fijar_wifi(prender)
        return "Prendí el Wi-Fi." if prender else "Apagué el Wi-Fi."

    def bluetooth(prender: bool) -> str:
        equipo.fijar_bluetooth(prender)
        return "Prendí el Bluetooth." if prender else "Apagué el Bluetooth."

    # --- Energía -----------------------------------------------------------------------

    def bloquear_pantalla() -> str:
        equipo.bloquear()
        return "Bloqueé la pantalla."

    def suspender() -> str:
        equipo.energia_del_equipo("suspender")
        return "Suspendo la computadora."

    def comprobar_energia(accion: str) -> str | None:
        if accion not in _ACCIONES_DE_ENERGIA:
            return f"«{accion}» no es una opción: apagar, reiniciar o cerrar_sesion."
        return None

    def apagar_o_reiniciar(accion: str) -> str:
        equipo.energia_del_equipo(accion)
        return f"{_ACCIONES_DE_ENERGIA[accion]}: en marcha."

    # --- Portapapeles y captura --------------------------------------------------------

    def leer_portapapeles() -> str:
        texto, tipo = equipo.leer_portapapeles()
        if not tipo:
            return "El portapapeles está vacío."
        if not texto:
            return f"Lo copiado no es texto ({tipo}); no lo puedo leer."
        recorte = texto[:6000]
        return "Texto copiado" + (" (recortado)" if len(texto) > 6000 else "") + f":\n{recorte}"

    def copiar_al_portapapeles(texto: str) -> str:
        equipo.escribir_portapapeles(texto)
        return "Listo, está en el portapapeles."

    def captura_de_pantalla() -> str:
        destino = carpeta_de_capturas() / f"Cece {datetime.now():%Y-%m-%d %H-%M-%S}.png"
        return f"Guardé la captura en {equipo.captura_de_pantalla(destino)}."

    # --- Aplicaciones abiertas ------------------------------------------------------------

    def _buscar_abierta(nombre: str) -> Any:
        buscado = nombre.casefold().strip()
        abiertas = equipo.aplicaciones_abiertas()
        exacta = [a for a in abiertas if a.nombre.casefold() == buscado]
        parecidas = exacta or [a for a in abiertas if buscado in a.nombre.casefold()]
        return parecidas[0] if len(parecidas) == 1 else None

    def aplicaciones_abiertas() -> str:
        abiertas = equipo.aplicaciones_abiertas()
        if not abiertas:
            return "No encontré aplicaciones abiertas."
        return "Aplicaciones abiertas: " + ", ".join(a.nombre for a in abiertas) + "."

    def comprobar_cierre(nombre: str) -> str | None:
        if _buscar_abierta(nombre) is None:
            abiertas = ", ".join(a.nombre for a in equipo.aplicaciones_abiertas()) or "ninguna"
            return f"No hay una aplicación abierta que se llame «{nombre}» (abiertas: {abiertas})."
        return None

    def describir_cierre(nombre: str) -> str:
        abierta = _buscar_abierta(nombre)
        if abierta is None:
            return f"Cerrar «{nombre}»"
        return f"Cerrar {abierta.nombre}: lo que no esté guardado se puede perder"

    def cerrar_aplicacion(nombre: str) -> str:
        abierta = _buscar_abierta(nombre)
        if abierta is None:
            return f"No encontré «{nombre}» abierta."
        equipo.cerrar(abierta.pids)
        return f"Le pedí a {abierta.nombre} que se cierre."

    # --- Música --------------------------------------------------------------------------

    def _decir_sonando(sonando: Any) -> str:
        if not sonando.titulo:
            return f"En {sonando.reproductor} no hay nada cargado."
        estado = {"Playing": "suena", "Paused": "está en pausa"}.get(sonando.estado, "está parado")
        de = f" de {sonando.artista}" if sonando.artista else ""
        return f"En {sonando.reproductor} {estado} «{sonando.titulo}»{de}."

    def controlar_musica(accion: str) -> str:
        if accion not in _ACCIONES_DE_MUSICA:
            return f"«{accion}» no es una opción: {', '.join(_ACCIONES_DE_MUSICA)}."
        try:
            return _decir_sonando(musica.ordenar(_ACCIONES_DE_MUSICA[accion]))
        except musica.SinReproductor as motivo:
            return str(motivo)

    def reproducir_en_spotify(que: str, tipo: str = "") -> str:
        """Con la cuenta conectada, busca y le da play; si no, abre la búsqueda."""
        import urllib.parse

        def abrir_busqueda(motivo: str) -> str:
            equipo.abrir("spotify:search:" + urllib.parse.quote(que))
            return f"{motivo} Abrí la búsqueda de «{que}» en Spotify para que el usuario elija."

        if not spotify.conectada():
            return abrir_busqueda(
                "Spotify no está conectado a Cece (se conecta en Preferencias → General), así "
                "que no puedo darle play directo."
            )
        try:
            encontrado = spotify.buscar(que, tipo)
            if encontrado is None:
                return abrir_busqueda(f"No encontré «{que}» en Spotify.")
            spotify.reproducir(encontrado.uri, equipo.abrir)
        except spotify.SinSpotify as motivo:
            return abrir_busqueda(f"{motivo}")
        return f"Puse {encontrado.decir()} en Spotify."

    def que_suena() -> str:
        try:
            return _decir_sonando(musica.que_suena())
        except musica.SinReproductor as motivo:
            return str(motivo)

    return [
        Herramienta(
            nombre="ajustar_volumen",
            descripcion=(
                "El volumen general. Sin parámetros dice el actual; nivel pone un "
                "porcentaje (0 a 100: «a la mitad» es 50, «al máximo» es 100); cambio sube "
                "o baja un poco (+10, -10); silenciar en true o false silencia o vuelve a "
                "activar el sonido."
            ),
            parametros=(
                Parametro("nivel", "integer", "El volumen en porcentaje.", False),
                Parametro("cambio", "integer", "Cuánto subir (+) o bajar (-).", False),
                Parametro("silenciar", "boolean", "Silenciar o no.", False),
            ),
            ejecutar=_intentar(ajustar_volumen),
            destructiva=False,
            disparadores=(r"\bvolumen\b", r"\bsilencia(lo|la)?\b", r"\bmutea\b"),
            describir=lambda **a: "Ajustar el volumen",
        ),
        Herramienta(
            nombre="ajustar_brillo",
            descripcion=(
                "El brillo de la pantalla. Sin parámetros dice el actual; nivel pone un "
                "porcentaje; cambio sube o baja (+10, -10)."
            ),
            parametros=(
                Parametro("nivel", "integer", "El brillo en porcentaje.", False),
                Parametro("cambio", "integer", "Cuánto subir (+) o bajar (-).", False),
            ),
            ejecutar=_intentar(ajustar_brillo),
            destructiva=False,
            disparadores=(r"\bbrillo\b",),
            describir=lambda **a: "Ajustar el brillo",
        ),
        Herramienta(
            nombre="modo_oscuro",
            descripcion=(
                "Cambia el tema: el de toda la computadora (de=computadora) o sólo el de "
                "Cece, esta ventana (de=cece). «Ponete en modo oscuro», «tu tema», «tus "
                "colores» es cece; «la compu», «el escritorio», «Ubuntu», «todo» es "
                "computadora. Si no se entiende cuál, dejá de vacío: no adivines."
            ),
            parametros=(
                Parametro(
                    "tema", "string", "oscuro, claro, o sistema («seguí el tema del sistema»)."
                ),
                Parametro("de", "string", "computadora, cece, o vacío si no está claro.", False),
            ),
            ejecutar=_intentar(modo_oscuro),
            destructiva=False,
            ajustar=_de_quien_es_el_tema,
            disparadores=(
                r"\bmodo (oscuro|claro|noche)\b",
                r"\btema (oscuro|claro|del sistema)\b",
            ),
            describir=lambda tema, de="": (
                f"Poner {'toda la computadora' if de == 'computadora' else 'a Cece'} en modo {tema}"
                if de in ("computadora", "cece")
                else "Preguntar qué tema cambiar"
            ),
        ),
        Herramienta(
            nombre="no_molestar",
            descripcion="Activa (true) o desactiva (false) «no molestar»: sin notificaciones.",
            parametros=(Parametro("activar", "boolean", "true para activarlo."),),
            ejecutar=_intentar(no_molestar),
            destructiva=False,
            disparadores=(r"\bno molestar\b",),
            describir=lambda activar: f"{'Activar' if activar else 'Desactivar'} «no molestar»",
        ),
        Herramienta(
            nombre="wifi",
            descripcion="Prende (true) o apaga (false) el Wi-Fi.",
            parametros=(Parametro("prender", "boolean", "true para prenderlo."),),
            ejecutar=_intentar(wifi),
            destructiva=False,
            disparadores=(r"\b(prende|apaga|activa|desactiva)(me)? el wi-?fi\b",),
            describir=lambda prender: f"{'Prender' if prender else 'Apagar'} el Wi-Fi",
        ),
        Herramienta(
            nombre="bluetooth",
            descripcion="Prende (true) o apaga (false) el Bluetooth.",
            parametros=(Parametro("prender", "boolean", "true para prenderlo."),),
            ejecutar=_intentar(bluetooth),
            destructiva=False,
            disparadores=(r"\b(prende|apaga|activa|desactiva)(me)? el bluetooth\b",),
            describir=lambda prender: f"{'Prender' if prender else 'Apagar'} el Bluetooth",
        ),
        Herramienta(
            nombre="estado_del_equipo",
            descripcion=(
                "Cómo está la computadora: batería, uso de CPU y memoria, espacio libre "
                "en disco, temperatura y hace cuánto está prendida."
            ),
            ejecutar=_intentar(equipo.estado),
            destructiva=False,
            disparadores=(r"\b(bateria|memoria ram|espacio (libre|en (el )?disco)|temperatura)\b",),
            describir=lambda: "Mirar el estado de la computadora",
        ),
        Herramienta(
            nombre="estado_de_la_red",
            descripcion="A qué red está conectada la computadora y su dirección local.",
            ejecutar=_intentar(equipo.red),
            destructiva=False,
            describir=lambda: "Mirar la conexión de red",
        ),
        Herramienta(
            nombre="bloquear_pantalla",
            descripcion="Bloquea la pantalla (para volver hace falta la clave de la sesión).",
            ejecutar=_intentar(bloquear_pantalla),
            destructiva=False,
            disparadores=(r"\bbloquea(me)? (la pantalla|la compu|la computadora)\b",),
            describir=lambda: "Bloquear la pantalla",
        ),
        Herramienta(
            nombre="suspender",
            descripcion="Suspende la computadora (queda en reposo; se despierta con una tecla).",
            ejecutar=_intentar(suspender),
            destructiva=False,
            disparadores=(r"\bsuspende(la)?\b",),
            describir=lambda: "Suspender la computadora",
        ),
        Herramienta(
            nombre="apagar_o_reiniciar",
            descripcion=(
                "Apaga o reinicia la computadora, o cierra la sesión. accion: apagar, "
                "reiniciar o cerrar_sesion. Requiere que el usuario lo confirme."
            ),
            parametros=(Parametro("accion", "string", "apagar, reiniciar o cerrar_sesion."),),
            ejecutar=_intentar(apagar_o_reiniciar),
            destructiva=True,
            disparadores=(r"\b(apaga|reinicia)(la)? (la )?(compu|computadora|maquina)\b",),
            describir=lambda accion: (
                f"{_ACCIONES_DE_ENERGIA.get(accion, accion)}: lo que no esté guardado se pierde"
            ),
            comprobar=comprobar_energia,
        ),
        Herramienta(
            nombre="leer_portapapeles",
            descripcion="Lee el texto que el usuario copió (el portapapeles).",
            ejecutar=_intentar(leer_portapapeles),
            destructiva=False,
            disparadores=(r"\b(lo que copie|el portapapeles|lo copiado)\b",),
            describir=lambda: "Leer el portapapeles",
        ),
        Herramienta(
            nombre="copiar_al_portapapeles",
            descripcion="Pone un texto en el portapapeles, para que el usuario lo pegue.",
            parametros=(Parametro("texto", "string", "El texto a copiar."),),
            ejecutar=_intentar(copiar_al_portapapeles),
            destructiva=False,
            describir=lambda texto: f"Copiar al portapapeles «{texto[:50]}»",
        ),
        Herramienta(
            nombre="captura_de_pantalla",
            descripcion="Saca una captura de la pantalla y la guarda en Imágenes.",
            ejecutar=_intentar(captura_de_pantalla),
            destructiva=False,
            disparadores=(r"\b(captura|screenshot)\b",),
            describir=lambda: "Sacar una captura de pantalla",
        ),
        Herramienta(
            nombre="aplicaciones_abiertas",
            descripcion="Qué aplicaciones del menú están abiertas ahora.",
            ejecutar=_intentar(aplicaciones_abiertas),
            destructiva=False,
            describir=lambda: "Mirar qué aplicaciones están abiertas",
        ),
        Herramienta(
            nombre="cerrar_aplicacion",
            descripcion=(
                "Cierra una aplicación abierta, por su nombre. Requiere que el usuario lo "
                "confirme: lo que no esté guardado se puede perder."
            ),
            parametros=(Parametro("nombre", "string", "El nombre de la aplicación."),),
            ejecutar=_intentar(cerrar_aplicacion),
            destructiva=True,
            # «¿A qué hora cierra la farmacia?» también dice «cerrá» (normalizar
            # lo lleva a voseo): el agente insistía con cerrar una aplicación y
            # el modelo prometía «Cerraré la aplicación» (3 de 3, 29/09/2026).
            disparadores=(r"^(?!.*\b(a|hasta) que hora\b).*\bcerra(me|la|lo)?\b",),
            describir=describir_cierre,
            comprobar=comprobar_cierre,
        ),
        Herramienta(
            nombre="controlar_musica",
            descripcion=(
                "Controla lo que ya está sonando (Spotify, el navegador, otros): accion "
                "pausar, seguir, siguiente, anterior o parar. «Poné la siguiente canción» o "
                "«pasá de tema» es siguiente, sin preguntar cuál. Para poner algo por su "
                "nombre, usá reproducir_en_spotify."
            ),
            parametros=(
                Parametro("accion", "string", "pausar, seguir, siguiente, anterior, parar."),
            ),
            ejecutar=_intentar(controlar_musica),
            destructiva=False,
            disparadores=(
                # «El tema» es una canción, salvo el de los colores: «seguí el tema
                # del sistema» hacía insistir con la música (25/09/2026).
                r"\b(pausa|para|segui|pone|pasa)(la|lo)? (la musica|el tema"
                r"(?! (del sistema|oscuro|claro))|la cancion)\b",
                r"\b(siguiente|anterior) (tema|cancion)\b",
            ),
            describir=lambda accion: f"Música: {accion}",
        ),
        Herramienta(
            nombre="reproducir_en_spotify",
            descripcion=(
                "Pone en Spotify una playlist, una canción, un artista o un álbum por su "
                "nombre (busca primero en las playlists del usuario). tipo: playlist, "
                "cancion, album o artista, si el usuario lo dijo."
            ),
            parametros=(
                Parametro("que", "string", "El nombre: de la playlist, la canción, etc."),
                Parametro("tipo", "string", "playlist, cancion, album o artista.", False),
            ),
            ejecutar=_intentar(reproducir_en_spotify),
            destructiva=False,
            internet=True,
            # «Poné la siguiente canción» no es buscar: eso es controlar_musica.
            disparadores=(
                r"\b(pone|reproduci|busca)(me)? .*(playlist|album|tema de|cancion de|musica de)\b",
                r"\bpone(me)? algo de\b",
                r"\bquiero escuchar\b",
            ),
            describir=lambda que, tipo="": f"Poner «{que}» en Spotify",
        ),
        Herramienta(
            nombre="que_suena",
            descripcion="Qué canción o video está sonando, y en qué reproductor.",
            ejecutar=_intentar(que_suena),
            destructiva=False,
            disparadores=(r"\bque (tema|cancion) (es|suena|esta sonando)\b",),
            describir=lambda: "Mirar qué está sonando",
        ),
    ]
