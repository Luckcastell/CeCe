"""La configuración, en un TOML que se puede editar a mano.

Regla heredada de MultiHerramientaLinux y Cece Personalizada: **la
configuración nunca puede impedir que la aplicación arranque**. Una clave que
falta cae al valor por defecto, una que sobra se ignora con un aviso, y un valor
inválido se reemplaza avisando. Sólo un archivo que ni siquiera es TOML detiene
el arranque, y con un mensaje que dice qué mirar.

Hay dos excepciones deliberadas a «reemplazar avisando», las dos por seguridad:

- Una dirección de motor que no sea de esta máquina se descarta: la charla no
  puede salir de la computadora por un error de tipeo (PLAN.md §11).
- Un hash de contraseña roto **no** vuelve al de fábrica, que sería bajar la
  guardia: queda como está, y las acciones destructivas quedan bloqueadas
  hasta corregirlo.
"""

from __future__ import annotations

import logging
import tomllib
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import tomli_w

from ce_ce.core import paths
from ce_ce.core.dictation.modelos import MODELO_POR_DEFECTO, MODELOS
from ce_ce.core.lectura.velocidad import (
    VELOCIDAD_MAXIMA,
    VELOCIDAD_MINIMA,
    VELOCIDAD_POR_DEFECTO,
)
from ce_ce.core.seguridad import pin
from ce_ce.core.speech.voices import ALL_VOICES, DEFAULT_VOICE

log = logging.getLogger(__name__)


class ConfigError(Exception):
    """El archivo de configuración no se puede leer. Lleva un mensaje accionable."""


# Única fuente de verdad de los motores disponibles: la factoría la importa.
MOTORES_VALIDOS = frozenset({"ollama"})
VOCES_VALIDAS = frozenset(voz.key for voz in ALL_VOICES)
MODELOS_DE_DICTADO = frozenset(modelo.clave for modelo in MODELOS)
_HOSTS_LOCALES = frozenset({"127.0.0.1", "localhost", "::1"})


@dataclass(frozen=True)
class ConfigCerebro:
    motor: str = "ollama"
    modelo: str = "qwen3:4b-instruct"
    direccion: str = "http://127.0.0.1:11434"
    temperatura: float = 0.3
    # Tokens de contexto. Se fija a mano porque el valor de Ollama cambia entre
    # versiones, y si queda corto recorta el principio de la charla —el prompt de
    # sistema incluido— sin avisar. El prompt con las herramientas ocupa ~700.
    contexto: int = 8192
    # Dejar que el modelo razone antes de contestar. Más lento; algunos modelos
    # sólo usan bien las herramientas así (ver evaluaciones/).
    razonar: bool = False


@dataclass(frozen=True)
class ConfigVoz:
    # Leer en voz alta las respuestas de Cece.
    leer: bool = True
    voz: str = DEFAULT_VOICE
    velocidad: float = VELOCIDAD_POR_DEFECTO


@dataclass(frozen=True)
class ConfigDictado:
    modelo: str = MODELO_POR_DEFECTO
    # Enviar solo lo dictado apenas se termina de hablar, o dejarlo en la caja
    # para revisarlo y mandarlo con Enter. Se alterna con el botón de la barra.
    enviar_solo: bool = True
    # Silencio que cierra una frase: por debajo de medio segundo corta a mitad
    # de oración; por encima de dos, la espera se hace incómoda.
    silencio_ms: int = 800
    # Llamada sola («Cece»), cuántos segundos espera el pedido antes de volver
    # a dormirse (y, si la ventana la abrió la voz, de cerrarla).
    espera_del_pedido: int = 6
    # Escuchar todo el tiempo y despertar al oír «Cece». Arranca apagada: el
    # micrófono abierto gasta CPU y batería.
    escucha_continua: bool = False
    # Apagar la escucha continua al desenchufar: a batería la CPU va a ~1 GHz.
    apagar_con_bateria: bool = True


@dataclass(frozen=True)
class ConfigAudio:
    # Nombre de nodo de PipeWire (`node.name`), que es estable entre sesiones; el
    # serial cambia cada vez. Vacío es «el predeterminado del sistema».
    microfono: str = ""
    salida: str = ""
    # Qué hacer si la salida elegida no está (los auriculares apagados): «callar»
    # sigue sólo por escrito; «predeterminada» habla por los parlantes.
    si_falta_la_salida: str = "callar"
    # Con la escucha continua y los parlantes, cancelar el eco para que Cece no
    # se oiga a sí misma. Con auriculares no se levanta, no hace falta.
    cancelar_eco: bool = True


@dataclass(frozen=True)
class ConfigSeguridad:
    pin_hash: str = pin.HASH_DE_FABRICA
    intentos: int = 3


@dataclass(frozen=True)
class ConfigCharlas:
    # Guardar sola la charla después de cada respuesta. Apagado, al salir o
    # cambiar de charla con cambios sin guardar, se pregunta.
    autoguardado: bool = False


@dataclass(frozen=True)
class ConfigGeneral:
    # Cerrar la ventana la esconde y Cece sigue viva: escuchando «Cece» y
    # avisando los recordatorios. Salir del todo es Ctrl+Q. Apagado, cerrar la
    # ventana la termina, como antes de la Fase 6.
    seguir_al_cerrar: bool = True
    # Abrir Cece sola al iniciar la sesión, sin ventana. Se refleja en
    # ~/.config/autostart/ce-ce.desktop (sysint/autoarranque.py).
    arrancar_al_iniciar_sesion: bool = False
    # Los colores de la ventana de Cece (no los del escritorio): «sistema»
    # sigue a GNOME, «claro» y «oscuro» lo fijan. Ver `TEMAS`.
    tema: str = "sistema"


@dataclass(frozen=True)
class ConfigAvisos:
    # Avisar cuando la batería baja de este porcentaje. 0 no avisa.
    bateria_baja: int = 15


@dataclass(frozen=True)
class ConfigTerminal:
    # Que Cece pueda ejecutar comandos: cubre lo que no tiene herramienta propia.
    permitir: bool = True
    # Los de sólo lectura (una lista cerrada: ls, df, uptime…) sin contraseña.
    # Todo lo demás la pide siempre. Decidido por el usuario el 23/09/2026.
    lectura_sin_contrasena: bool = True
    # Los que modifican, sin contraseña. Apagado de fábrica: prenderlo apaga la
    # regla de que lo destructivo pide la clave escrita, y por eso Preferencias
    # pide la contraseña para prenderlo (pedido del usuario, 24/09/2026).
    modificacion_sin_contrasena: bool = False


@dataclass(frozen=True)
class ConfigInternet:
    # Las herramientas que salen a internet: clima, búsqueda, dólar, Wikipedia,
    # leer una página. Sólo viaja la consulta, nunca la charla.
    permitir: bool = True


@dataclass(frozen=True)
class ConfigSpotify:
    # El Client ID de la app que el usuario creó en developer.spotify.com. No
    # es secreto (el flujo PKCE no usa uno); los permisos van en spotify.json.
    client_id: str = ""


@dataclass(frozen=True)
class ConfigOneDrive:
    # El Client ID de una app propia en entra.microsoft.com (cliente público,
    # sin secreto). Vacío: se usa la cuenta de Cuentas en línea de GNOME, si hay.
    client_id: str = ""


@dataclass(frozen=True)
class ConfigGoogleDrive:
    # El Client ID del cliente OAuth «de escritorio» del proyecto de Google
    # Cloud del usuario. El secreto no va acá: se guarda con el acceso
    # (`google_drive.json`, 0600).
    client_id: str = ""
    # El proyecto quedó «En prueba» (publicarlo pide páginas propias en un
    # dominio verificado): Google vence el acceso cada 7 días y Cece avisa un
    # día antes. Decidido por el usuario el 27/09/2026.
    en_prueba: bool = True


@dataclass(frozen=True)
class ConfigClaude:
    # Pensar con Claude en vez del modelo local, por Claude Code y con la
    # cuenta Pro o Max del usuario: gasta de los límites de su plan, nunca
    # crédito aparte (core/cerebro/claude.py). Apagado de fábrica porque la
    # charla sale de la computadora; si Claude no está, contesta el local.
    usar: bool = False
    modelo: str = "sonnet"


@dataclass(frozen=True)
class Config:
    cerebro: ConfigCerebro = ConfigCerebro()
    voz: ConfigVoz = ConfigVoz()
    dictado: ConfigDictado = ConfigDictado()
    audio: ConfigAudio = ConfigAudio()
    seguridad: ConfigSeguridad = ConfigSeguridad()
    charlas: ConfigCharlas = ConfigCharlas()
    general: ConfigGeneral = ConfigGeneral()
    avisos: ConfigAvisos = ConfigAvisos()
    terminal: ConfigTerminal = ConfigTerminal()
    internet: ConfigInternet = ConfigInternet()
    spotify: ConfigSpotify = ConfigSpotify()
    claude: ConfigClaude = ConfigClaude()
    onedrive: ConfigOneDrive = ConfigOneDrive()
    google_drive: ConfigGoogleDrive = ConfigGoogleDrive()


# Los temas de la ventana de Cece (`general.tema`).
TEMAS = ("sistema", "claro", "oscuro")
# Los alias de Claude Code: siempre el último modelo de cada familia.
MODELOS_DE_CLAUDE = ("sonnet", "opus", "haiku")
RESPALDOS_DE_SALIDA = frozenset({"callar", "predeterminada"})


def cargar(ruta: Path | None = None) -> Config:
    """Lee la configuración. Devuelve la de fábrica si el archivo no existe."""
    archivo = ruta or paths.config_file()
    if not archivo.exists():
        return Config()

    try:
        with archivo.open("rb") as abierto:
            crudo = tomllib.load(abierto)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(
            f"El archivo de configuración {archivo} tiene un error de sintaxis: {error}.\n"
            "Corregilo o borralo para volver a los valores de fábrica."
        ) from error
    except OSError as error:
        log.warning("No se pudo leer %s: %s", archivo, error)
        return Config()

    return _combinar(crudo)


def guardar(config: Config, ruta: Path | None = None) -> None:
    """Escribe la configuración. Un fallo al guardar no puede tirar la aplicación."""
    archivo = ruta or paths.config_file()
    try:
        archivo.parent.mkdir(parents=True, exist_ok=True)
        with archivo.open("wb") as abierto:
            tomli_w.dump(asdict(config), abierto)
    except OSError as error:
        log.warning("No se pudo guardar la configuración en %s: %s", archivo, error)


def _combinar(crudo: dict[str, Any]) -> Config:
    secciones = {campo.name for campo in fields(Config)}
    for clave in crudo:
        if clave not in secciones:
            log.warning("Se ignora la sección desconocida «%s» de la configuración.", clave)

    return _validar(
        Config(
            cerebro=_seccion(ConfigCerebro(), crudo.get("cerebro"), "cerebro"),
            voz=_seccion(ConfigVoz(), crudo.get("voz"), "voz"),
            dictado=_seccion(ConfigDictado(), crudo.get("dictado"), "dictado"),
            audio=_seccion(ConfigAudio(), crudo.get("audio"), "audio"),
            seguridad=_seccion(ConfigSeguridad(), crudo.get("seguridad"), "seguridad"),
            charlas=_seccion(ConfigCharlas(), crudo.get("charlas"), "charlas"),
            general=_seccion(ConfigGeneral(), crudo.get("general"), "general"),
            avisos=_seccion(ConfigAvisos(), crudo.get("avisos"), "avisos"),
            terminal=_seccion(ConfigTerminal(), crudo.get("terminal"), "terminal"),
            internet=_seccion(ConfigInternet(), crudo.get("internet"), "internet"),
            spotify=_seccion(ConfigSpotify(), crudo.get("spotify"), "spotify"),
            claude=_seccion(ConfigClaude(), crudo.get("claude"), "claude"),
            onedrive=_seccion(ConfigOneDrive(), crudo.get("onedrive"), "onedrive"),
            google_drive=_seccion(ConfigGoogleDrive(), crudo.get("google_drive"), "google_drive"),
        )
    )


def _seccion(de_fabrica: Any, crudo: Any, nombre: str) -> Any:
    if not isinstance(crudo, dict):
        return de_fabrica

    conocidos = {campo.name for campo in fields(de_fabrica)}
    cambios: dict[str, Any] = {}
    for clave, valor in crudo.items():
        if clave not in conocidos:
            log.warning("Se ignora la clave desconocida «%s.%s».", nombre, clave)
            continue
        esperado = getattr(de_fabrica, clave)
        if isinstance(esperado, bool) and not isinstance(valor, bool):
            log.warning("«%s.%s» debería ser verdadero o falso; se ignora.", nombre, clave)
            continue
        if isinstance(esperado, float) and isinstance(valor, int) and not isinstance(valor, bool):
            valor = float(valor)
        if not isinstance(valor, type(esperado)) or (
            isinstance(valor, bool) and not isinstance(esperado, bool)
        ):
            log.warning(
                "«%s.%s» debería ser %s; se ignora.", nombre, clave, type(esperado).__name__
            )
            continue
        cambios[clave] = valor

    return replace(de_fabrica, **cambios)


def es_direccion_local(direccion: str) -> bool:
    try:
        partes = urlsplit(direccion)
    except ValueError:
        return False
    return partes.scheme in ("http", "https") and partes.hostname in _HOSTS_LOCALES


def _validar(config: Config) -> Config:
    de_fabrica = Config()

    cerebro = config.cerebro
    if cerebro.motor not in MOTORES_VALIDOS:
        log.warning("Motor desconocido «%s»; se usa %s.", cerebro.motor, de_fabrica.cerebro.motor)
        cerebro = replace(cerebro, motor=de_fabrica.cerebro.motor)
    if not es_direccion_local(cerebro.direccion):
        log.warning(
            "«cerebro.direccion» (%s) no es de esta máquina y la charla tiene que quedar "
            "local; se usa %s.",
            cerebro.direccion,
            de_fabrica.cerebro.direccion,
        )
        cerebro = replace(cerebro, direccion=de_fabrica.cerebro.direccion)
    if not cerebro.modelo.strip():
        cerebro = replace(cerebro, modelo=de_fabrica.cerebro.modelo)
    cerebro = replace(
        cerebro,
        temperatura=_acotar(cerebro.temperatura, 0.0, 2.0, "cerebro.temperatura"),
        contexto=int(_acotar(cerebro.contexto, 2048, 131072, "cerebro.contexto")),
    )

    voz = config.voz
    if voz.voz not in VOCES_VALIDAS:
        log.warning("Voz desconocida «%s»; se usa %s.", voz.voz, DEFAULT_VOICE)
        voz = replace(voz, voz=DEFAULT_VOICE)
    voz = replace(
        voz,
        velocidad=_acotar(voz.velocidad, VELOCIDAD_MINIMA, VELOCIDAD_MAXIMA, "voz.velocidad"),
    )

    dictado = config.dictado
    if dictado.modelo not in MODELOS_DE_DICTADO:
        log.warning(
            "Modelo de dictado desconocido «%s»; se usa %s.", dictado.modelo, MODELO_POR_DEFECTO
        )
        dictado = replace(dictado, modelo=MODELO_POR_DEFECTO)
    dictado = replace(
        dictado,
        silencio_ms=int(_acotar(dictado.silencio_ms, 300, 3000, "dictado.silencio_ms")),
        espera_del_pedido=int(
            _acotar(dictado.espera_del_pedido, 3, 30, "dictado.espera_del_pedido")
        ),
    )

    audio = config.audio
    if audio.si_falta_la_salida not in RESPALDOS_DE_SALIDA:
        log.warning(
            "«audio.si_falta_la_salida» desconocido (%s); se usa «callar».",
            audio.si_falta_la_salida,
        )
        audio = replace(audio, si_falta_la_salida="callar")

    seguridad = config.seguridad
    if not pin.es_hash_valido(seguridad.pin_hash):
        log.warning(
            "«seguridad.pin_hash» está roto: las acciones destructivas quedan bloqueadas. "
            "Arreglalo con `ce-ce --cambiar-pin`."
        )
    seguridad = replace(
        seguridad, intentos=int(_acotar(seguridad.intentos, 1, 5, "seguridad.intentos"))
    )

    avisos = replace(
        config.avisos,
        bateria_baja=int(_acotar(config.avisos.bateria_baja, 0, 50, "avisos.bateria_baja")),
    )

    general = config.general
    if general.tema not in TEMAS:
        log.warning("Tema desconocido «%s»; se usa el del sistema.", general.tema)
        general = replace(general, tema="sistema")

    claude = config.claude
    if claude.modelo not in MODELOS_DE_CLAUDE:
        log.warning("Modelo de Claude desconocido «%s»; se usa sonnet.", claude.modelo)
        claude = replace(claude, modelo="sonnet")

    return Config(
        cerebro=cerebro,
        voz=voz,
        dictado=dictado,
        audio=audio,
        seguridad=seguridad,
        charlas=config.charlas,
        general=general,
        avisos=avisos,
        terminal=config.terminal,
        internet=config.internet,
        spotify=config.spotify,
        claude=claude,
        onedrive=config.onedrive,
        google_drive=config.google_drive,
    )


def _acotar(valor: float, minimo: float, maximo: float, nombre: str) -> float:
    acotado = max(minimo, min(maximo, valor))
    if acotado != valor:
        log.warning("«%s» fuera de rango (%s); se usa %s.", nombre, valor, acotado)
    return acotado
