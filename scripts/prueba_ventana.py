"""Abre la ventana de verdad y la maneja como lo haría una persona.

No necesita Ollama: usa un motor guionado y una papelera simulada, así que no
se borra nada. Comprueba el recorrido de la Fase 2 —mensaje, respuesta en
fragmentos, tarjeta de contraseña con un intento fallido, cortar una
respuesta, el historial al reabrir— y guarda capturas de cada momento.

    uv run python scripts/prueba_ventana.py              # capturas en /tmp/ce-ce-capturas
    uv run python scripts/prueba_ventana.py --tema claro # o «oscuro»; por defecto, el del sistema
    uv run python scripts/prueba_ventana.py --capturas otra/carpeta

Usa carpetas XDG temporales: no toca la configuración ni el historial reales.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

_TEMPORAL = tempfile.mkdtemp(prefix="ce-ce-prueba-")
for variable in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
    os.environ[variable] = f"{_TEMPORAL}/{variable.lower()}"

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

from ce_ce.app import Aplicacion  # noqa: E402
from ce_ce.core.cerebro.mensajes import LlamadaHerramienta, Mensaje, Respuesta  # noqa: E402
from ce_ce.core.charla import Estado  # noqa: E402
from ce_ce.core.config import Config  # noqa: E402
from ce_ce.core.herramientas.base import Herramienta, Parametro  # noqa: E402
from ce_ce.core.herramientas.registro import Registro  # noqa: E402
from ce_ce.core.herramientas.sistema import MOVER_A_PAPELERA  # noqa: E402
from ce_ce.core.historial import Historial  # noqa: E402
from ce_ce.core.seguridad.guardian import PedidoConfirmacion  # noqa: E402
from ce_ce.core.voz import AVISO_DE_CONTRASENA, VozDeCece  # noqa: E402
from ce_ce.sysint import autoarranque  # noqa: E402
from ce_ce.sysint.eco import MICROFONO_LIMPIO, SALIDA_DE_CECE  # noqa: E402
from ce_ce.ui import ventana as modulo_ventana  # noqa: E402
from ce_ce.ui.mensajes import (  # noqa: E402
    Aviso,
    LineaDeAccion,
    MensajeDeCece,
    MensajeDelUsuario,
    TarjetaDeConfirmacion,
)
from ce_ce.ui.ventana import VentanaDeCharla  # noqa: E402

# Las notificaciones de verdad saldrían en el escritorio de quien corre la
# prueba: se anotan en vez de mostrarse.
NOTIFICACIONES: list[str] = []
modulo_ventana.notificar = lambda titulo, cuerpo, icono="": NOTIFICACIONES.append(cuerpo)  # type: ignore[assignment]

PAUSA_ENTRE_FRAGMENTOS = 0.15


class MotorGuionado:
    """Contesta en fragmentos, con una pausa entre uno y otro, como un modelo."""

    def __init__(self, *respuestas: tuple[list[str], LlamadaHerramienta | None]) -> None:
        self._respuestas = list(respuestas)

    def responder(
        self,
        mensajes: Sequence[Mensaje],
        herramientas: Sequence[dict[str, Any]],
        al_escribir: Callable[[str], None],
    ) -> Respuesta:
        fragmentos, llamada = self._respuestas.pop(0)
        for fragmento in fragmentos:
            time.sleep(PAUSA_ENTRE_FRAGMENTOS)
            al_escribir(fragmento)
        return Respuesta("".join(fragmentos), (llamada,) if llamada else ())


class Papelera:
    def __init__(self) -> None:
        self.movidos: list[str] = []

    def mover(self, ruta: str) -> str:
        self.movidos.append(ruta)
        return f"Mandé {ruta} a la papelera."


def registro_simulado(papelera: Papelera) -> Registro:
    return Registro(
        [
            Herramienta(
                nombre="mover_a_papelera",
                descripcion="Manda un archivo a la papelera.",
                ejecutar=papelera.mover,
                parametros=(Parametro("ruta", "string", "El archivo."),),
                describir=lambda ruta: f"Mover a la papelera el archivo {ruta}",
                disparadores=MOVER_A_PAPELERA.disparadores,
            )
        ]
    )


# Una respuesta larga, para que la charla no entre en la ventana.
# Tres renglones por fragmento: tiene que desbordar aunque la ventana abra
# maximizada, sin tardar más que la espera de la prueba.
LARGA = [
    "".join(f"Renglón {3 * i + j}: texto de relleno para ocupar lugar.\n" for j in range(3))
    for i in range(40)
]

GUION = (
    (["¡Hola! ", "Soy Cece. ", "¿En qué te ayudo?"], None),
    (LARGA, None),
    (
        ["Voy a mandarlo a la papelera."],
        LlamadaHerramienta("mover_a_papelera", {"ruta": "/home/usuario/Descargas/viejo.zip"}),
    ),
    (["Listo, ", "ya está en la papelera."], None),
    (["Te cuento una historia larga: ", "había una vez ", "un ", "asistente ", "que ", "…"], None),
    (["Dale, lo anoto."], None),
)


class LectorDeMentira:
    """Anota lo que se le manda decir, sin sonar."""

    def __init__(self) -> None:
        self.dicho: list[str] = []
        self.callado = 0

    @property
    def esta_leyendo(self) -> bool:
        return False

    def encolar(self, texto: str) -> None:
        self.dicho.append(texto)

    def callar(self) -> None:
        self.callado += 1


class VozDeMentira:
    """Lo que la ventana usa de `ControlDeVoz`, con la voz de verdad pero sin Piper."""

    def __init__(self) -> None:
        self.lector = LectorDeMentira()
        self.voz = VozDeCece(self.lector)
        self.leyendo = False
        self.salidas: list[Any] = []
        self.salida_forzada = ""

    def salida_disponible(self) -> bool:
        return True

    def refrescar(self) -> None:
        pass

    def por_auriculares(self) -> bool:
        # Con auriculares no se levanta la cancelación de eco: la prueba no toca
        # PipeWire. Que se prenda y se apague se comprueba aparte.
        return True

    def forzar_salida(self, nombre: str) -> None:
        self.salida_forzada = nombre

    def etiqueta_de_salida(self) -> str:
        return "Salida predeterminada"

    def aplicar(self, config: Config) -> None:
        self.voz.activa = config.voz.leer

    def probar(self) -> None:
        self.lector.encolar("prueba")

    def cerrar(self) -> None:
        pass


class EcoDeMentira:
    """Lo que la ventana usa de `CancelacionDeEco`, sin levantar nada."""

    def __init__(self) -> None:
        self.encendida = False

    def encender(self, microfono: str = "", salida: str = "") -> tuple[str, str]:
        self.encendida = True
        return MICROFONO_LIMPIO, SALIDA_DE_CECE

    def apagar(self) -> None:
        self.encendida = False


class DictadoDeMentira:
    """Lo que la ventana usa de `ControlDeDictado`, sin micrófono ni Whisper."""

    def __init__(self) -> None:
        self.escuchando = False
        self.continua = False
        self._esperando = False
        self.microfono_forzado = ""
        self.ventana: VentanaDeCharla | None = None

    @property
    def dormida(self) -> bool:
        return self.continua and not self._esperando

    def encender_continua(self, encender: bool) -> None:
        # Como el de verdad: con la escucha continua, el micrófono queda abierto.
        self.continua = encender
        self.escuchando = encender
        self._esperando = False
        self._avisar()

    def forzar_microfono(self, nombre: str) -> None:
        self.microfono_forzado = nombre

    def oir_una_voz(self) -> None:
        """Como si alguien hubiera empezado a hablar."""
        assert self.ventana is not None
        self.ventana._al_oir_una_voz()  # noqa: SLF001

    def alternar(self) -> None:
        self.detener() if self.escuchando else self.empezar()

    def empezar(self) -> None:
        self.escuchando = True
        self._avisar()

    def detener(self) -> None:
        self.escuchando = False
        self._avisar()

    def decir(self, texto: str) -> None:
        """Como si se hubiera dictado una frase y Whisper la entregara."""
        assert self.ventana is not None
        self.ventana.recibir_dictado(texto)

    def aplicar(self, config: Config) -> None:
        pass

    def microfonos(self) -> list[Any]:
        return []

    def cerrar(self) -> None:
        pass

    def _avisar(self) -> None:
        if self.ventana is not None:
            self.ventana._actualizar_dictado()  # noqa: SLF001


def capturar(ventana: Gtk.Window, ruta: Path) -> bool:
    """Dibuja la ventana en un PNG, sin depender de herramientas del escritorio.

    Si el compositor no la está mostrando (tapada, en otro escritorio), GTK no
    tiene qué dibujar: se prueba con el contenido y, si tampoco, se avisa.
    """
    for widget in (ventana, ventana.get_child()):
        if widget is None:
            continue
        instantanea = Gtk.Snapshot()
        Gtk.WidgetPaintable.new(widget).snapshot(
            instantanea, widget.get_width(), widget.get_height()
        )
        nodo = instantanea.to_node()
        if nodo is not None:
            textura = ventana.get_native().get_renderer().render_texture(nodo, None)
            textura.save_to_png(str(ruta))
            return True
    print(f"    (no se pudo capturar {ruta.name}: la ventana no se está dibujando)")
    return False


def hijos(ventana: VentanaDeCharla) -> list[Gtk.Widget]:
    lista = ventana._lista  # noqa: SLF001
    resultado = []
    hijo = lista.get_first_child()
    while hijo is not None:
        resultado.append(hijo)
        hijo = hijo.get_next_sibling()
    return resultado


def de_tipo(ventana: VentanaDeCharla, tipo: type) -> list[Any]:
    return [h for h in hijos(ventana) if isinstance(h, tipo)]


class AplicacionDePrueba(Aplicacion):
    """La aplicación sin su ventana de verdad.

    La prueba arma las suyas al activarse; sin esto, `Aplicacion.do_activate`
    corría igual y abría una ventana real, con dictado real, que precargaba
    Whisper: como la caché es temporal, lo bajaba de Hugging Face (146 MB) en
    cada corrida (visto el 23/09/2026 por el aviso «unauthenticated requests to
    the HF Hub»).
    """

    def do_activate(self) -> None:
        pass


class Prueba:
    def __init__(self, capturas: Path, tema: str) -> None:
        self.capturas = capturas
        self.tema = tema
        self.fallas: list[str] = []
        self.pasos = 0
        self.papelera = Papelera()
        self.historial_ruta = Path(_TEMPORAL) / "historial.sqlite3"
        self.app = AplicacionDePrueba(unica=False)
        self.app.connect("activate", self._arrancar)
        self._recorrido: Iterator[Callable[[], bool] | float | None] | None = None

    def comprobar(self, condicion: bool, descripcion: str) -> None:
        self.pasos += 1
        marca = "✓" if condicion else "✗"
        print(f"  {marca} {descripcion}", flush=True)
        if not condicion:
            self.fallas.append(descripcion)

    def captura(self, ventana: Gtk.Window, nombre: str) -> None:
        ruta = self.capturas / f"{nombre}.png"
        capturar(ventana, ruta)
        print(f"    captura: {ruta}", flush=True)

    def _arrancar(self, _app: Adw.Application) -> None:
        self.app.hold()
        esquemas = {"claro": Adw.ColorScheme.FORCE_LIGHT, "oscuro": Adw.ColorScheme.FORCE_DARK}
        if self.tema in esquemas:
            Adw.StyleManager.get_default().set_color_scheme(esquemas[self.tema])
        self._recorrido = self.recorrido()
        GLib.timeout_add(50, self._avanzar)

    def _avanzar(self) -> bool:
        """Cada paso del recorrido devuelve: una condición a esperar, o una pausa."""
        assert self._recorrido is not None
        try:
            paso = next(self._recorrido)
        except StopIteration:
            self.app.release()
            self.app.quit()
            return False
        except Exception as error:  # un paso roto termina la prueba, no la cuelga
            import traceback

            traceback.print_exc()
            self.comprobar(False, f"el recorrido se cortó: {type(error).__name__}: {error}")
            self.app.release()
            self.app.quit()
            return False
        if callable(paso):
            self._esperar(paso, time.monotonic() + 10)
        else:
            GLib.timeout_add(int((paso or 0.05) * 1000), self._avanzar)
        return False

    def _esperar(self, condicion: Callable[[], bool], hasta: float) -> None:
        def mirar() -> bool:
            if condicion():
                GLib.idle_add(self._avanzar)
                return False
            if time.monotonic() > hasta:
                self.comprobar(False, "se esperó demasiado (10 s)")
                GLib.idle_add(self._avanzar)
                return False
            return True

        GLib.timeout_add(50, mirar)

    def nueva_ventana(
        self, guion: tuple[tuple[list[str], LlamadaHerramienta | None], ...] = GUION
    ) -> VentanaDeCharla:
        ventana = VentanaDeCharla(
            self.app,
            Config(),
            motor=MotorGuionado(*guion),
            registro=registro_simulado(self.papelera),
            historial=Historial(self.historial_ruta),
            voz=VozDeMentira(),
            dictado=DictadoDeMentira(),
        )
        ventana.dictado.ventana = ventana
        ventana.present()
        return ventana

    def recorrido(self) -> Iterator[Callable[[], bool] | float | None]:
        print("Primera ventana", flush=True)
        ventana = self.nueva_ventana()
        yield 0.8
        self.comprobar(ventana._bienvenida is not None, "sin historial, se ve la bienvenida")  # noqa: SLF001
        self.captura(ventana, "1-bienvenida")

        # La caja de texto crece con lo escrito hasta un tope, y después se desplaza.
        texto = ventana._texto.get_buffer()  # noqa: SLF001
        caja = ventana._desplazable_del_texto  # noqa: SLF001
        vacia = caja.get_height()
        self.comprobar(vacia < 40, f"vacía, la caja de texto mide una línea ({vacia} px)")
        texto.set_text("\n".join(["una línea"] * 30))
        # Se espera a que llegue a su alto, no un tiempo fijo: con la máquina
        # ocupada GTK tarda más en acomodar el texto.
        # Mientras tanto, nunca pasa del tope: ni por un instante.
        altos: list[int] = []
        GLib.timeout_add(5, lambda: altos.append(caja.get_height()) or len(altos) < 100)
        yield lambda: caja.get_height() >= 150
        yield 0.6
        self.comprobar(
            max(altos) <= 170,
            f"con 30 líneas se frena en el tope ({caja.get_height()} px, "
            f"nunca más de {max(altos)} px)",
        )
        texto.set_text("")
        yield lambda: caja.get_height() == vacia
        self.comprobar(True, f"al borrar vuelve a su alto ({caja.get_height()} px)")

        # Escribir y mandar con Enter, como una persona.
        ventana._texto.get_buffer().set_text("hola")  # noqa: SLF001
        ventana._al_tocar_enviar()  # noqa: SLF001
        yield (
            lambda: (
                ventana.charla.estado is Estado.PENSANDO or bool(de_tipo(ventana, MensajeDeCece))
            )
        )
        yield (
            lambda: ventana.charla.estado is Estado.LISTA and bool(de_tipo(ventana, MensajeDeCece))
        )
        yield 0.3
        usuario = de_tipo(ventana, MensajeDelUsuario)
        cece = de_tipo(ventana, MensajeDeCece)
        self.comprobar(len(usuario) == 1, "el mensaje escrito aparece a la derecha")
        self.comprobar(
            len(cece) == 1 and cece[0]._texto == "¡Hola! Soy Cece. ¿En qué te ayudo?",  # noqa: SLF001
            "la respuesta llegó completa, armada de fragmentos",
        )
        self.comprobar(ventana._bienvenida is None, "la bienvenida se fue")  # noqa: SLF001
        dicho = ventana.voz.lector.dicho
        self.comprobar(
            dicho == ["¡Hola!", "Soy Cece.", "¿En qué te ayudo?"],
            f"la respuesta se leyó en voz alta, frase por frase ({dicho})",
        )
        self.comprobar(texto.get_char_count() == 0, "la caja de texto quedó vacía")
        self.captura(ventana, "2-primera-respuesta")

        # Una respuesta larga: la vista la sigue, y Page Up desde la caja de
        # texto la frena sin que lo que sigue llegando la arrastre de vuelta.
        ajuste = ventana._desplazable.get_vadjustment()  # noqa: SLF001

        def al_final() -> bool:
            return ajuste.get_value() >= ajuste.get_upper() - ajuste.get_page_size() - 60

        ventana.enviar("contame algo largo, en muchos renglones")
        print(f"    ventana de {ventana.get_width()}×{ventana.get_height()}", flush=True)
        yield lambda: ajuste.get_upper() > ajuste.get_page_size() * 1.3
        yield 0.5
        self.comprobar(al_final(), "mientras escribe, la vista sigue lo último")
        ventana._al_apretar_en_el_texto(None, Gdk.KEY_Page_Up, 0, 0)  # noqa: SLF001
        yield 0.1
        arriba = ajuste.get_value()
        self.comprobar(not al_final(), "Page Up desde la caja de texto sube la charla")
        yield lambda: ventana.charla.estado is Estado.LISTA
        yield 0.3
        self.comprobar(
            not al_final() and abs(ajuste.get_value() - arriba) < 1,
            "lo que siguió llegando no la arrastró hacia abajo",
        )
        for _ in range(30):
            ventana._al_apretar_en_el_texto(None, Gdk.KEY_Page_Down, 0, 0)  # noqa: SLF001
        yield 0.2
        self.comprobar(al_final(), "Page Down vuelve al final")
        self.comprobar(ventana._siguiendo, "y al llegar al final vuelve a seguir")  # noqa: SLF001

        # Una acción destructiva: tarjeta, un intento fallido, después el bueno.
        ventana.enviar("borrá el zip viejo de Descargas")
        yield lambda: bool(de_tipo(ventana, TarjetaDeConfirmacion))
        yield 0.3
        tarjeta = de_tipo(ventana, TarjetaDeConfirmacion)[0]
        self.comprobar(
            ventana.charla.estado is Estado.ESPERANDO_CONTRASENA,
            "el estado es «esperando la contraseña»",
        )
        self.comprobar(
            "viejo.zip" in tarjeta._accion.get_text(),  # noqa: SLF001
            "la tarjeta dice qué archivo, con la ruta que armó el código",
        )
        self.comprobar(not self.papelera.movidos, "todavía no se movió nada")
        self.comprobar(
            ventana.voz.lector.dicho[-1] == AVISO_DE_CONTRASENA,
            "el pedido de contraseña se avisó por voz",
        )
        self.comprobar(al_final(), "al aparecer la tarjeta, la vista sigue abajo (no salta arriba)")
        self.captura(ventana, "3-tarjeta")

        tarjeta._campo.set_text("abcd")  # noqa: SLF001
        tarjeta._autorizar()  # noqa: SLF001
        yield 0.2
        self.comprobar(
            tarjeta._error.get_visible() and "números" in tarjeta._error.get_text(),  # noqa: SLF001
            "letras en la contraseña: se avisa sin gastar un intento",
        )

        tarjeta._campo.set_text("1111")  # noqa: SLF001
        tarjeta._autorizar()  # noqa: SLF001
        yield lambda: "incorrecta" in tarjeta._error.get_text()  # noqa: SLF001
        self.comprobar(
            "Quedan 2" in tarjeta._error.get_text(),  # noqa: SLF001
            "contraseña equivocada: la misma tarjeta avisa y quedan 2 intentos",
        )
        self.comprobar(not self.papelera.movidos, "con la equivocada no se movió nada")
        self.captura(ventana, "4-contrasena-incorrecta")

        tarjeta._campo.set_text("2020")  # noqa: SLF001
        tarjeta._autorizar()  # noqa: SLF001
        yield lambda: ventana.charla.estado is Estado.LISTA
        yield 0.3
        self.comprobar(
            self.papelera.movidos == ["/home/usuario/Descargas/viejo.zip"],
            "con la correcta se movió, una sola vez",
        )
        self.comprobar(not de_tipo(ventana, TarjetaDeConfirmacion), "la tarjeta desapareció")
        self.comprobar(
            al_final(), "después de autorizar, la vista sigue abajo (no salta al primer mensaje)"
        )
        self.comprobar(
            ventana.voz.lector.dicho[-3:]
            == [
                AVISO_DE_CONTRASENA,
                "Voy a mandarlo a la papelera.",
                "Listo, ya está en la papelera.",
            ],
            "en un pedido de acción, lo de Cece se leyó al final del turno",
        )
        acciones = de_tipo(ventana, LineaDeAccion)
        self.comprobar(len(acciones) == 1, "en su lugar quedó la línea de la acción")
        self.comprobar(
            len(de_tipo(ventana, MensajeDeCece)) == 4,
            "la respuesta quedó partida en dos mensajes, con la acción en el medio",
        )
        self.captura(ventana, "5-accion-hecha")

        # Cortar una respuesta a la mitad.
        ventana.enviar("contame algo largo")
        yield lambda: len(de_tipo(ventana, MensajeDeCece)) == 5
        yield 0.35
        callado_antes = ventana.voz.lector.callado
        ventana._al_tocar_enviar()  # el botón, que ahora es «cortar»  # noqa: SLF001
        yield lambda: ventana.charla.estado is Estado.LISTA
        yield 0.2
        avisos = [a for a in de_tipo(ventana, Aviso)]
        self.comprobar(bool(avisos), "cortar deja el aviso «Respuesta cortada»")
        ultimo = de_tipo(ventana, MensajeDeCece)[-1]._texto  # noqa: SLF001
        self.comprobar(
            "asistente" not in ultimo, f"lo cortado no siguió escribiéndose ({ultimo!r})"
        )
        self.comprobar(ventana.voz.lector.callado > callado_antes, "cortar también calla la voz")
        self.captura(ventana, "6-cortada")

        # Preferencias: apagar la lectura se aplica y queda guardado.
        self.comprobar(
            not ventana._etiqueta_salida.get_visible(),  # noqa: SLF001
            "angosta, la cabecera muestra sólo el ícono de la salida",
        )
        preferencias = ventana.mostrar_preferencias()
        yield 1.0
        self.captura(ventana, "6b-preferencias")
        preferencias.leer.set_active(False)
        yield 0.1
        config = Path(os.environ["XDG_CONFIG_HOME"]) / "ce-ce" / "config.toml"
        self.comprobar(
            not ventana.voz.voz.activa and config.exists() and "leer = false" in config.read_text(),
            "apagar la lectura en las preferencias se aplica y se guarda",
        )
        preferencias.leer.set_active(True)

        # La página «General» (Fase 6): lo que Cece recuerda y el arranque.
        ventana.memoria.recordar("La hermana del usuario se llama Ana.")
        preferencias.mostrar_memoria()
        yield 0.2
        self.comprobar(
            "La hermana del usuario se llama Ana." in _textos(preferencias.grupo_recuerdos),
            "las preferencias muestran lo que Cece recuerda",
        )
        preferencias.al_iniciar.set_active(True)
        yield 0.2
        self.comprobar(
            autoarranque.instalado() and "--segundo-plano" in autoarranque.ruta().read_text(),
            "«abrirla al iniciar la sesión» deja el arranque en ~/.config/autostart",
        )
        preferencias.al_iniciar.set_active(False)
        yield 0.2
        self.comprobar(not autoarranque.instalado(), "y apagarlo lo saca")

        # Comandos que modifican sin contraseña: prenderlo pide la contraseña.
        for clave, queda in (("1111", False), ("2020", True)):
            preferencias.modificacion.set_active(True)
            # El diálogo se apila sobre Preferencias, pero lo tiene la ventana.
            yield lambda: isinstance(ventana.get_visible_dialog(), Adw.AlertDialog)
            dialogo = ventana.get_visible_dialog()
            dialogo.get_extra_child().set_text(clave)
            responder(dialogo, "Prender")
            yield 0.3
            self.comprobar(
                preferencias.modificacion.get_active() is queda
                and ventana._config.terminal.modificacion_sin_contrasena is queda,  # noqa: SLF001
                f"«los que modifican, sin contraseña» con la clave {'buena' if queda else 'mala'}: "
                f"{'se prende' if queda else 'sigue apagado'}",
            )
        preferencias.modificacion.set_active(False)
        yield 0.2
        self.comprobar(
            not ventana._config.terminal.modificacion_sin_contrasena,  # noqa: SLF001
            "apagarlo no pide nada",
        )
        preferencias.force_close()
        yield 0.4

        # El dictado: el micrófono calla a Cece, y lo dictado se envía solo con 🎤.
        dictado = ventana.dictado
        ventana.activate_action("win.dictar", None)
        yield 0.2
        self.comprobar(
            dictado.escuchando and ventana.voz.voz.en_pausa,
            "el micrófono se abre y, mientras escucha, Cece no habla",
        )
        self.comprobar(
            ventana._microfono.has_css_class("destructive-action"),  # noqa: SLF001
            "el botón del micrófono se pone rojo",
        )
        self.captura(ventana, "6c-escuchando")
        dictado.decir("anotá que el jueves hay reunión")
        yield (
            lambda: (
                ventana.charla.estado is Estado.LISTA and len(de_tipo(ventana, MensajeDeCece)) == 6
            )
        )
        yield 0.2
        ultimo = de_tipo(ventana, MensajeDelUsuario)[-1]
        self.comprobar(
            ventana.charla.entradas[-2].origen.value == "voz" and "Dicho" in _textos(ultimo),
            "lo dictado se envió solo, marcado como dicho",
        )
        self.comprobar(not dictado.escuchando, "y el micrófono se cerró: una frase, un mensaje")

        # Modo revisar: lo dictado queda en la caja, sin enviarse.
        ventana._modo_dictado.set_active(False)  # noqa: SLF001
        ventana.activate_action("win.dictar", None)
        dictado.decir("esto lo reviso")
        dictado.decir("antes de mandarlo")
        yield 0.2
        caja = ventana._texto.get_buffer()  # noqa: SLF001
        texto_en_caja = caja.get_text(caja.get_start_iter(), caja.get_end_iter(), False)
        self.comprobar(
            texto_en_caja == "esto lo reviso antes de mandarlo" and dictado.escuchando,
            f"en modo revisar queda en la caja y sigue escuchando ({texto_en_caja!r})",
        )
        config = Path(os.environ["XDG_CONFIG_HOME"]) / "ce-ce" / "config.toml"
        self.comprobar(
            "enviar_solo = false" in config.read_text(), "el modo de dictado quedó guardado"
        )
        ventana.activate_action("win.dictar", None)
        caja.set_text("")
        ventana._modo_dictado.set_active(True)  # noqa: SLF001
        yield 0.2

        # Escucha continua: queda esperando que la llamen, y se la puede cortar
        # hablándole encima.
        dictado.encender_continua(True)
        yield 0.2
        self.comprobar(
            dictado.dormida and "Esperando" in ventana._titulo.get_subtitle(),  # noqa: SLF001
            f"con la escucha continua, queda esperando ({ventana._titulo.get_subtitle()})",  # noqa: SLF001
        )
        self.comprobar(
            not ventana.voz.voz.en_pausa,
            "con la escucha continua, Cece puede hablar aunque el micrófono esté abierto",
        )
        ventana.voz.leyendo = True
        callado_antes = ventana.voz.lector.callado
        dictado.oir_una_voz()
        yield 0.1
        self.comprobar(
            ventana.voz.lector.callado > callado_antes,
            "si le hablan encima mientras habla, se calla",
        )
        ventana.voz.leyendo = False

        # Con parlantes se levanta la cancelación de eco, y Cece pasa a hablar
        # por sus nodos. Con un cancelador de mentira: acá no se toca PipeWire.
        eco = EcoDeMentira()
        ventana._eco = eco  # noqa: SLF001
        ventana.voz.por_auriculares = lambda: False  # type: ignore[method-assign]
        dictado.encender_continua(False)
        dictado.encender_continua(True)
        yield 0.2
        self.comprobar(
            eco.encendida
            and ventana.voz.salida_forzada == SALIDA_DE_CECE
            and dictado.microfono_forzado == MICROFONO_LIMPIO,
            "con parlantes, la cancelación de eco se prende y le cambia los nodos",
        )
        dictado.encender_continua(False)
        yield 0.2
        self.comprobar(
            not eco.encendida and not ventana.voz.salida_forzada and not dictado.microfono_forzado,
            "al apagar la escucha continua, la cancelación de eco se va",
        )
        ventana.voz.por_auriculares = lambda: True  # type: ignore[method-assign]
        yield 0.2

        # Fase 6: cerrar la ventana la esconde, y Cece sigue viva.
        entradas = len(ventana.charla.entradas)
        ventana.close()
        yield 0.3
        self.comprobar(
            not ventana.get_visible() and len(ventana.charla.entradas) == entradas,
            "cerrar la esconde, sin preguntar nada, y la charla sigue igual",
        )
        self.comprobar(
            len(NOTIFICACIONES) == 1 and "Ctrl+Q" in NOTIFICACIONES[0],
            "y avisa una vez, con una notificación, que sigue viva",
        )
        ventana.memoria.agendar("Sacar la ropa", datetime.now() - timedelta(seconds=1))
        ventana.avisos.mirar_recordatorios()
        yield 0.2
        self.comprobar(
            any("Sacar la ropa" in dicho for dicho in ventana.voz.lector.dicho)
            and "Sacar la ropa" in NOTIFICACIONES[-1],
            "un recordatorio suena en voz alta y se notifica con la ventana cerrada",
        )
        self.comprobar(not ventana.memoria.vencidos(), "y no vuelve a sonar")

        # La llaman por su nombre con la ventana cerrada: aparece. Si la
        # llamaron sola y no dicen nada, se vuelve a cerrar como con la X.
        ventana._al_despertar()  # noqa: SLF001
        yield 0.3
        self.comprobar(
            ventana.get_visible(), "si la llaman por su nombre con la ventana cerrada, aparece"
        )
        ventana._al_no_pidieron_nada()  # noqa: SLF001
        yield 0.3
        self.comprobar(
            not ventana.get_visible() and not ventana.saliendo,
            "si la llamaron sola y no dijeron nada, se vuelve a cerrar (no sale del todo)",
        )
        ventana._al_despertar()  # noqa: SLF001
        yield 0.3
        caja.set_text("empiezo a escribir")
        ventana._al_no_pidieron_nada()  # noqa: SLF001
        yield 0.2
        self.comprobar(ventana.get_visible(), "pero si empezaron a escribir, queda abierta")
        caja.set_text("")
        ventana.close()
        yield 0.3
        # El doble clic en las barras: lo atrapa cada barra (ui/barras.py). El
        # doble clic de verdad no se puede simular: esto mira que esté puesto.
        from ce_ce.ui.barras import NOMBRE

        def atrapa(barra: Gtk.Widget) -> bool:
            controles = barra.observe_controllers()
            return any(
                controles.get_item(i).get_name() == NOMBRE for i in range(controles.get_n_items())
            )

        self.comprobar(
            all(atrapa(b) for b in ventana._barras),  # noqa: SLF001
            "las barras de arriba y abajo atrapan el doble clic (no maximiza)",
        )
        ventana.pedir_confirmacion(PedidoConfirmacion("olvidar", "Olvidar «algo»", 3))
        yield 0.3
        self.comprobar(
            ventana.get_visible(), "si hace falta la contraseña, la ventana escondida aparece"
        )
        self.comprobar(
            "Sacar la ropa" in _textos(ventana._lista),  # noqa: SLF001
            "y el recordatorio quedó escrito en la charla",
        )
        ventana._quitar_tarjeta()  # noqa: SLF001

        # Cerrar del todo (Ctrl+Q) con cambios sin guardar: pregunta, y se guarda.
        ventana.saliendo = True
        ventana.close()
        yield lambda: isinstance(ventana.get_visible_dialog(), Adw.AlertDialog)
        pregunta = ventana.get_visible_dialog()
        self.comprobar(
            pregunta.get_heading() == "¿Guardar la charla?",
            "al salir con cambios sin guardar, pregunta si guardar",
        )
        yield 0.6  # que termine la animación, para la captura
        self.captura(ventana, "7-pregunta-al-salir")
        responder(pregunta, "Guardar")
        yield lambda: getattr(ventana.get_visible_dialog(), "entrada", None) is not None
        nombre = ventana.get_visible_dialog()
        self.comprobar(
            nombre.entrada.get_text() == "hola",
            f"sugiere un nombre sacado del primer mensaje ({nombre.entrada.get_text()!r})",
        )
        nombre.entrada.set_text("Charla de prueba")
        responder(nombre, "Guardar")
        yield lambda: not ventana.get_visible()
        self.comprobar(True, "después de guardar, la ventana se cerró")
        guardadas = Historial(self.historial_ruta).listar()
        self.comprobar(
            [c.nombre for c in guardadas] == ["Charla de prueba"], "la charla quedó guardada"
        )

        print("Segunda ventana", flush=True)
        otra = self.nueva_ventana(
            ((["Sí, me acuerdo."], None), (["Anotado."], None), (["Dale."], None), (["Ok."], None))
        )
        yield 0.8
        self.comprobar(otra._bienvenida is not None, "arranca con una charla nueva, vacía")  # noqa: SLF001
        filas = otra.panel.filas()
        self.comprobar(len(filas) == 1, "el panel muestra la charla guardada")
        otra._boton_panel.set_active(True)  # noqa: SLF001
        yield 0.8
        self.captura(otra, "8-panel")
        otra.cambiar_de_charla(filas[0].charla.id)
        yield 0.5
        self.comprobar(
            len(de_tipo(otra, MensajeDeCece)) >= 4 and len(de_tipo(otra, LineaDeAccion)) == 1,
            "al abrirla vuelve la transcripción entera",
        )
        self.comprobar(
            bool(otra.charla._agente.memoria()),  # noqa: SLF001
            "y vuelve la memoria de Cece",
        )
        self.comprobar(otra._titulo.get_title() == "Charla de prueba", "el título es su nombre")  # noqa: SLF001

        # Renombrar desde el menú de la fila.
        otra._renombrar(filas[0].charla.id)  # noqa: SLF001
        yield lambda: getattr(otra.get_visible_dialog(), "entrada", None) is not None
        dialogo = otra.get_visible_dialog()
        dialogo.entrada.set_text("Tesis")
        responder(dialogo, "Renombrar")
        yield 0.3
        self.comprobar(
            otra.panel.filas()[0].get_title() == "Tesis" and otra._titulo.get_title() == "Tesis",  # noqa: SLF001
            "renombrada en el panel y en el título",
        )

        # Cambiar de charla con cambios sin guardar: pregunta; «No guardar» los tira.
        otra.enviar("¿te acordás de lo que borramos?")
        yield lambda: otra.charla.estado is Estado.LISTA and otra.charla.sin_guardar
        yield 0.2
        self.comprobar(
            "sin guardar" in otra._titulo.get_subtitle(), "el subtítulo avisa «sin guardar»"
        )  # noqa: SLF001
        otra.cambiar_de_charla(None)
        yield lambda: isinstance(otra.get_visible_dialog(), Adw.AlertDialog)
        responder(otra.get_visible_dialog(), "No guardar")
        yield 0.3
        self.comprobar(otra._bienvenida is not None, "«No guardar» abre la charla nueva")  # noqa: SLF001
        tesis = Historial(self.historial_ruta).abrir(filas[0].charla.id)
        self.comprobar(
            tesis is not None and not any("acordás" in e.texto for e in tesis.entradas),
            "y lo no guardado no llegó al disco",
        )

        # El botón de guardar de la cabecera, con el mouse.
        otra.enviar("apuntá que el lunes hay que pagar la luz")
        yield lambda: otra.charla.estado is Estado.LISTA and otra.charla.sin_guardar
        otra._boton_guardar.emit("clicked")  # noqa: SLF001
        yield lambda: getattr(otra.get_visible_dialog(), "entrada", None) is not None
        dialogo = otra.get_visible_dialog()
        dialogo.entrada.set_text("Apuntes")
        responder(dialogo, "Guardar")
        yield lambda: not otra.charla.sin_guardar
        self.comprobar(len(otra.panel.filas()) == 2, "el botón de guardar de la cabecera guarda")

        # Autoguardado: se guarda sola, y se recuerda en la configuración.
        otra.cambiar_de_charla(None)
        yield 0.3
        otra.panel.interruptor.set_active(True)
        otra.enviar("anotá que mañana hay reunión")
        yield lambda: otra.charla.estado is Estado.LISTA and not otra.charla.sin_guardar
        yield 0.3
        self.comprobar(
            len(otra.panel.filas()) == 3, "con autoguardado, la charla nueva se guardó sola"
        )
        config = Path(os.environ["XDG_CONFIG_HOME"]) / "ce-ce" / "config.toml"
        self.comprobar(
            config.exists() and "autoguardado = true" in config.read_text(),
            "el autoguardado quedó en la configuración",
        )

        # Borrar una guardada.
        otra._borrar(filas[0].charla.id)  # noqa: SLF001
        yield lambda: isinstance(otra.get_visible_dialog(), Adw.AlertDialog)
        responder(otra.get_visible_dialog(), "Borrar")
        yield 0.3
        self.comprobar(
            [f.get_title() for f in otra.panel.filas()]
            == ["anotá que mañana hay reunión", "Apuntes"],
            "borrada del panel",
        )
        todo = Path(self.historial_ruta).read_bytes()
        self.comprobar(
            b"2020" not in todo and b"1111" not in todo, "ninguna contraseña quedó guardada"
        )

        # Con autoguardado, salir no pregunta.
        otra.saliendo = True
        otra.close()
        yield 0.5
        self.comprobar(not otra.get_visible(), "con autoguardado, cerrar no pregunta")


def _textos(widget: Gtk.Widget) -> str:
    """Todo el texto de las etiquetas de un widget, para buscar en él."""
    partes = []
    hijo = widget.get_first_child()
    while hijo is not None:
        if isinstance(hijo, Gtk.Label):
            partes.append(hijo.get_text())
        partes.append(_textos(hijo))
        hijo = hijo.get_next_sibling()
    return " ".join(p for p in partes if p)


def responder(dialogo: Adw.AlertDialog, boton: str) -> None:
    """Toca de verdad el botón con ese texto.

    No alcanza con emitir «response»: con un clic real, libadwaita avisa
    «closed» antes que «response», y una versión que dependía de ese orden
    pasaba esta prueba y no andaba con el mouse.
    """
    encontrados = [b for b in _botones(dialogo) if b.get_label() == boton]
    assert encontrados, f"no hay un botón «{boton}» en el diálogo"
    encontrados[0].emit("clicked")


def _botones(widget: Gtk.Widget) -> list[Gtk.Button]:
    resultado = []
    hijo = widget.get_first_child()
    while hijo is not None:
        if isinstance(hijo, Gtk.Button):
            resultado.append(hijo)
        resultado += _botones(hijo)
        hijo = hijo.get_next_sibling()
    return resultado


def main() -> int:
    analizador = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    analizador.add_argument("--capturas", type=Path, default=Path("/tmp/ce-ce-capturas"))
    analizador.add_argument("--tema", choices=("sistema", "claro", "oscuro"), default="sistema")
    argumentos = analizador.parse_args()
    argumentos.capturas.mkdir(parents=True, exist_ok=True)

    prueba = Prueba(argumentos.capturas, argumentos.tema)
    prueba.app.run([sys.argv[0]])
    total = prueba.pasos
    if prueba.fallas:
        print(f"\n{len(prueba.fallas)} de {total} comprobaciones fallaron:")
        for falla in prueba.fallas:
            print(f"  ✗ {falla}")
        return 1
    print(f"\n{total} comprobaciones, todas bien.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
