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
import re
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
# Los atajos de GNOME viven en dconf, no en HOME: Preferencias → Cuentas los
# lee (y podría escribirlos). Que sean de mentira.
os.environ["GSETTINGS_BACKEND"] = "memory"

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
from ce_ce.core.seguridad import pin  # noqa: E402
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
    TarjetaDeEleccion,
    _ListaDeAcciones,
)
from ce_ce.ui.ventana import VentanaDeCharla  # noqa: E402

# Las notificaciones de verdad saldrían en el escritorio de quien corre la
# prueba: se anotan en vez de mostrarse.
NOTIFICACIONES: list[str] = []
modulo_ventana.notificar = lambda titulo, cuerpo, icono="": NOTIFICACIONES.append(cuerpo)  # type: ignore[assignment]

PAUSA_ENTRE_FRAGMENTOS = 0.15


class MotorGuionado:
    """Contesta en fragmentos, con una pausa entre uno y otro, como un modelo."""

    def __init__(
        self,
        *respuestas: tuple[list[str], LlamadaHerramienta | tuple[LlamadaHerramienta, ...] | None],
    ) -> None:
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
        if isinstance(llamada, tuple):  # varias juntas
            return Respuesta("".join(fragmentos), llamada)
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

    def probar_preferencias_nuevas(
        self, ventana: Any, preferencias: Any, config: Path
    ) -> Iterator[Any]:
        """Las seis páginas (25/09/2026): lo que cambia se aplica, se guarda, y lo
        que baja la guardia pide la contraseña."""
        paginas = [
            p.get_title()
            for p in _descendientes(preferencias)
            # La de los resultados de la búsqueda no tiene título: es de libadwaita.
            if isinstance(p, Adw.PreferencesPage) and p.get_title()
        ]
        self.comprobar(
            paginas == ["Voz", "Cerebro", "Permisos", "Cuentas", "Memoria", "General"],
            f"Preferencias tiene sus seis páginas ({paginas})",
        )
        for pagina in _descendientes(preferencias):
            if isinstance(pagina, Adw.PreferencesPage) and pagina.get_title():
                preferencias.set_visible_page(pagina)
                yield 0.5
                self.captura(ventana, f"6b-preferencias-{pagina.get_title().lower()}")

        # El doble clic en Preferencias también maximizaba: la hoja entera del
        # diálogo es un asa, además de sus barras. Cada asa tiene el bloqueo.
        from ce_ce.ui.barras import tiene_bloqueo

        asas = [w for w in _descendientes(preferencias) if isinstance(w, Gtk.WindowHandle)]
        self.comprobar(
            len(asas) >= 2 and all(tiene_bloqueo(a.get_parent()) for a in asas),
            f"en Preferencias, las {len(asas)} asas (la hoja y sus barras) atrapan el doble clic",
        )

        # El tema de Cece (25/09/2026): Preferencias, el menú ☰ y la voz, juntos.
        estilo = Adw.StyleManager.get_default()
        preferencias.tema.set_active_name("oscuro")
        yield 0.3
        self.comprobar(
            ventana._config.general.tema == "oscuro"  # noqa: SLF001
            and 'tema = "oscuro"' in config.read_text()
            and estilo.get_dark()
            and ventana._tema_del_menu.get_active_name() == "oscuro",  # noqa: SLF001
            "elegir Oscuro en Preferencias oscurece a Cece, se guarda y el menú lo muestra",
        )
        for pagina in _descendientes(preferencias):
            if isinstance(pagina, Adw.PreferencesPage) and pagina.get_title() == "General":
                preferencias.set_visible_page(pagina)
        yield 0.5
        self.captura(ventana, "6c-preferencias-oscuro")
        ventana._tema_del_menu.set_active_name("claro")  # noqa: SLF001
        yield 0.3
        self.comprobar(
            ventana._config.general.tema == "claro"  # noqa: SLF001
            and not estilo.get_dark()
            and preferencias.tema.get_active_name() == "claro",
            "elegir Claro en el menú aclara a Cece, y Preferencias abierta lo muestra",
        )
        respuesta = ventana._tema_desde_la_charla("sistema")  # noqa: SLF001
        yield 0.3
        self.comprobar(
            ventana._config.general.tema == "sistema"  # noqa: SLF001
            and estilo.get_color_scheme() == Adw.ColorScheme.DEFAULT
            and preferencias.tema.get_active_name() == "sistema"
            and ventana._tema_del_menu.get_active_name() == "sistema"  # noqa: SLF001
            and "no cambió" in respuesta,
            "pedido por la voz, «seguí el tema del sistema» cambia sólo a Cece",
        )
        # De vuelta al tema de la prueba (--tema), para las capturas que siguen.
        esquemas = {"claro": Adw.ColorScheme.FORCE_LIGHT, "oscuro": Adw.ColorScheme.FORCE_DARK}
        if self.tema in esquemas:
            estilo.set_color_scheme(esquemas[self.tema])

        # Cuentas → OneDrive (26/09/2026): el estado aparece (acá, sin cuenta).
        yield lambda: preferencias.onedrive_estado.get_subtitle() != "Revisando…"
        # Lee las Cuentas en línea de verdad: con o sin la de Microsoft. La app
        # propia no está (las carpetas de la prueba son temporales).
        estado = preferencias.onedrive_estado.get_subtitle()
        self.comprobar(
            (estado == "Sin conectar" or estado.startswith("Conectada por GNOME"))
            and preferencias._boton_onedrive.get_label() == "Conectar",  # noqa: SLF001
            "Cuentas muestra el estado de OneDrive",
        )
        self.comprobar(
            preferencias.drive_estado.get_subtitle() == "Sin conectar"
            and preferencias.drive_secreto.get_visible(),
            "Cuentas muestra Google Drive, con el lugar para el secreto",
        )

        # Voz: cuánto espera después de «Cece».
        preferencias.espera.set_value(10)
        yield 0.1
        self.comprobar(
            ventana._config.dictado.espera_del_pedido == 10  # noqa: SLF001
            and "espera_del_pedido = 10" in config.read_text(),
            "la espera después de «Cece» se cambia y se guarda",
        )
        preferencias.espera.set_value(6)

        # Permisos: bajar los intentos no pide nada; subirlos, la contraseña.
        preferencias.intentos.set_value(2)
        yield 0.1
        self.comprobar(
            ventana._config.seguridad.intentos == 2  # noqa: SLF001
            and ventana.charla._guardian._intentos == 2,  # noqa: SLF001
            "bajar los intentos no pide nada, y la charla ya los usa",
        )
        for clave, queda in (("1111", 2), ("2020", 4)):
            preferencias.intentos.set_value(4)
            yield lambda: isinstance(_dialogo(ventana), Adw.AlertDialog)
            _dialogo(ventana).get_extra_child().set_text(clave)
            responder(_dialogo(ventana), "Subir")
            yield 0.3
            self.comprobar(
                ventana._config.seguridad.intentos == queda  # noqa: SLF001
                and int(preferencias.intentos.get_value()) == queda,
                f"subir los intentos con la clave {'buena' if queda == 4 else 'mala'}: "
                f"quedan {queda}",
            )
        preferencias.intentos.set_value(3)
        yield 0.1

        # Permisos: cambiar la contraseña, con la actual mal y bien.
        for actual, nueva, cambia in (("1111", "4321", False), ("2020", "4321", True)):
            preferencias._cambiar_contrasena()  # noqa: SLF001
            yield lambda: getattr(_dialogo(ventana), "entradas", None) is not None
            entradas = _dialogo(ventana).entradas
            for entrada, texto in zip(entradas, (actual, nueva, nueva), strict=True):
                entrada.set_text(texto)
            responder(_dialogo(ventana), "Cambiar")
            yield 0.3
            vale = pin.verificar("4321", ventana._config.seguridad.pin_hash)  # noqa: SLF001
            self.comprobar(
                vale is cambia,
                f"cambiar la contraseña con la actual {'buena' if cambia else 'mala'}: "
                f"{'cambia' if cambia else 'no cambia'}",
            )
        self.comprobar(
            ventana.charla._guardian._verificar("4321"),  # noqa: SLF001
            "y la charla ya pide la nueva, sin reiniciar",
        )
        # Se vuelve a la de siempre: lo que sigue la usa.
        preferencias._cambiar_contrasena()  # noqa: SLF001
        yield lambda: getattr(_dialogo(ventana), "entradas", None) is not None
        volver = ("4321", "2020", "2020")
        for entrada, texto in zip(_dialogo(ventana).entradas, volver, strict=True):
            entrada.set_text(texto)
        responder(_dialogo(ventana), "Cambiar")
        yield 0.3
        self.comprobar(
            pin.verificar("2020", ventana._config.seguridad.pin_hash),  # noqa: SLF001
            "y se puede volver a la anterior",
        )

        # Memoria: las listas y la agenda, con un contacto agregado a mano.
        ventana.memoria.agregar_a_lista("súper", ["leche", "pan"])
        preferencias._agregar_contacto()  # noqa: SLF001
        yield lambda: getattr(_dialogo(ventana), "entradas", None) is not None
        for entrada, texto in zip(
            _dialogo(ventana).entradas, ("Lucía Pérez", "11 2345 6789", ""), strict=True
        ):
            entrada.set_text(texto)
        responder(_dialogo(ventana), "Guardar")
        yield 0.3
        contacto = ventana.memoria.contacto("Lucía Pérez")
        self.comprobar(
            contacto is not None and contacto.telefono == "5491123456789",
            "agregar un contacto a mano lo guarda, con el celular como lo usa WhatsApp",
        )
        self.comprobar(
            "Lucía Pérez" in _textos(preferencias.grupo_contactos)
            and "+54 9 11 2345-6789" in _textos(preferencias.grupo_contactos)
            and "Súper" in _textos(preferencias.grupo_listas),
            "la página Memoria muestra la agenda y las listas",
        )

        # Lugares (mapas, 29/09/2026): lo encontrado se confirma antes de guardar,
        # y la estrella elige el predeterminado. Sin salir a internet: se le
        # da lo que habría encontrado OpenStreetMap.
        from ce_ce.core.herramientas.mapas import Sitio

        preferencias._confirmar_lugar(  # noqa: SLF001
            "Casa", Sitio("Casa", "Avenida Corrientes 1234, San Nicolás", (-34.60, -58.38))
        )
        yield lambda: isinstance(_dialogo(ventana), Adw.AlertDialog)
        self.comprobar(
            "Avenida Corrientes 1234" in (_dialogo(ventana).get_body() or ""),
            "agregar un lugar muestra la dirección encontrada antes de guardarla",
        )
        responder(_dialogo(ventana), "Guardar")
        yield 0.3
        ventana.memoria.guardar_lugar("Trabajo", "Florida 100, San Nicolás", -34.60, -58.37)
        preferencias.mostrar_memoria()
        yield 0.2
        estrellas = [b for b in _botones(preferencias.grupo_lugares)
                     if b.get_tooltip_text() == "Usar como predeterminado"]  # fmt: skip
        self.comprobar(
            "Corrientes 1234" in _textos(preferencias.grupo_lugares) and len(estrellas) == 1,
            "la página Memoria muestra los lugares; el primero quedó predeterminado",
        )
        estrellas[0].emit("clicked")
        yield 0.2
        predeterminado = ventana.memoria.lugar_predeterminado()
        self.comprobar(
            predeterminado is not None and predeterminado.nombre == "Trabajo",
            "la estrella cambia el lugar predeterminado",
        )

        # General: el autoguardado es el mismo que el del panel. Prenderlo guarda
        # lo hablado, y lo que sigue necesita la charla sin guardar: se aparta.
        sin_guardar, ventana.charla.sin_guardar = ventana.charla.sin_guardar, False
        preferencias.autoguardado.set_active(True)
        yield 0.2
        self.comprobar(
            ventana.charla.autoguardado and ventana.panel.interruptor.get_active(),
            "el autoguardado de Preferencias es el mismo que el del panel",
        )
        preferencias.autoguardado.set_active(False)
        yield 0.2
        ventana.charla.sin_guardar = sin_guardar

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
        self,
        guion: tuple[
            tuple[list[str], LlamadaHerramienta | tuple[LlamadaHerramienta, ...] | None], ...
        ] = GUION,
        presentar: bool = True,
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
        if presentar:  # sin presentarla: como `ce-ce --segundo-plano`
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
        yield from self.probar_preferencias_nuevas(ventana, preferencias, config)
        preferencias.force_close()
        yield 0.4
        # El menú ☰, con los botones del tema arriba.
        boton_menu = next(
            w
            for w in _descendientes(ventana)
            if isinstance(w, Gtk.MenuButton) and w.get_icon_name() == "open-menu-symbolic"
        )
        boton_menu.popup()
        yield 0.6
        self.comprobar(
            ventana._tema_del_menu.get_ancestor(Gtk.PopoverMenu) is not None  # noqa: SLF001
            and ventana._tema_del_menu.get_mapped(),  # noqa: SLF001
            "el menú ☰ muestra los botones del tema",
        )
        boton_menu.popdown()
        yield 0.3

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

        # Minimizada: en Wayland `present()` no la desminimiza (25/09/2026).
        ventana.minimize()
        yield lambda: _suspendida(ventana)
        ventana._al_despertar()  # noqa: SLF001
        yield lambda: not _suspendida(ventana)
        self.comprobar(
            ventana.get_visible() and not _suspendida(ventana),
            "minimizada, la llaman por su nombre: vuelve a la pantalla",
        )
        ventana._al_no_pidieron_nada()  # noqa: SLF001
        yield lambda: _suspendida(ventana)
        self.comprobar(
            _suspendida(ventana) and ventana.get_visible(),
            "y si no piden nada, se vuelve a minimizar (no se cierra)",
        )
        ventana.close()
        yield 0.3
        # El doble clic en las barras: lo atrapa cada barra (ui/barras.py). El
        # doble clic de verdad no se puede simular: esto mira que esté puesto.
        from ce_ce.ui.barras import NOMBRE_DESPUES, tiene_bloqueo

        asas = [w for w in _descendientes(ventana) if isinstance(w, Gtk.WindowHandle)]
        self.comprobar(
            all(tiene_bloqueo(b) for b in ventana._barras)  # noqa: SLF001
            and len(asas) >= 2
            and all(tiene_bloqueo(a.get_parent()) for a in asas)
            and all(tiene_bloqueo(a.get_child(), NOMBRE_DESPUES) for a in asas),
            f"las barras y las {len(asas)} asas de la ventana atrapan el doble clic, "
            "antes y después de la caja de escribir",
        )
        for a in asas:  # dónde están, para cuando haya que buscar otra
            cadena, w = [], a
            while w is not None and w is not ventana:
                cadena.append(type(w).__name__)
                w = w.get_parent()
            print("    asa:", " < ".join(cadena[:5]), flush=True)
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
        # Borrar la que está abierta: no queda en pantalla sin guardar, se pasa
        # a una charla nueva (30/09/2026).
        abierta = otra.charla.id
        otra._borrar(abierta)  # noqa: SLF001
        yield lambda: isinstance(otra.get_visible_dialog(), Adw.AlertDialog)
        responder(otra.get_visible_dialog(), "Borrar")
        yield 0.4
        self.comprobar(
            otra.charla.id is None and not otra.charla.entradas
            and not otra.charla.sin_guardar and otra.get_visible_dialog() is None
            and abierta not in [f.charla.id for f in otra.panel.filas()],
            "borrar la charla abierta la cierra y deja una nueva, sin preguntar si guardar",
        )  # fmt: skip
        todo = Path(self.historial_ruta).read_bytes()
        self.comprobar(
            # Como número suelto: «2020» aparecía en los microsegundos de una hora
            # guardada (17:47:35.202097), y la prueba fallaba sin razón.
            not re.search(rb"(?<!\d)(2020|1111|4321)(?!\d)", todo),
            "ninguna contraseña quedó guardada",
        )

        # Con autoguardado, salir no pregunta.
        otra.saliendo = True
        otra.close()
        yield 0.5
        self.comprobar(not otra.get_visible(), "con autoguardado, cerrar no pregunta")

        # Doce acciones con contraseña pedidas juntas (29/09/2026): se elige de
        # a cuántas autorizarlas y cada grupo lleva una contraseña.
        print("Varias acciones juntas", flush=True)
        # Rutas largas: cada tarea ocupa más de un renglón.
        rutas = [
            f"/home/usuario/Descargas/Fotos del viaje a Bariloche con la familia/copia-{i}.jpg"
            for i in range(1, 13)
        ]
        lote = self.nueva_ventana(
            (
                ([], tuple(LlamadaHerramienta("mover_a_papelera", {"ruta": r}) for r in rutas)),
                (["Listo, las mandé a la papelera."], None),
            )
        )
        yield 0.5
        antes = len(self.papelera.movidos)
        lote.enviar("borrá las doce copias de Descargas")
        yield lambda: bool(de_tipo(lote, TarjetaDeEleccion))
        yield 0.3
        eleccion = de_tipo(lote, TarjetaDeEleccion)[0]
        textos = [b.get_label() for b in _botones(eleccion)]
        self.comprobar(
            textos == ["Autorizar una por una", "Autorizar de a 10", "Autorizar todas juntas",
                       "Cancelar"],
            f"la tarjeta ofrece una por una, de a 10 y todas ({textos})",
        )  # fmt: skip
        self.comprobar(
            "Las siguientes 12 tareas necesitan autorización escrita" in _textos(eleccion)
            and all(r in _textos(eleccion) for r in rutas),
            "y muestra las 12 tareas",
        )
        self.comprobar(lote.voz.lector.dicho[-1].startswith("Estas 12 tareas"), "se avisó por voz")
        lista = next(w for w in _descendientes(eleccion) if isinstance(w, _ListaDeAcciones))
        yield lambda: lista.get_max_content_height() != 10 * 46
        yield 0.3
        renglones = lista._etiquetas[0].get_layout().get_line_count()  # noqa: SLF001
        charla = lote._desplazable  # noqa: SLF001

        def entra(tarjeta: Gtk.Widget, lista: _ListaDeAcciones, hasta: int) -> None:
            """Se ven las primeras `hasta` sin desplazar la lista, salvo que la
            ventana sea tan baja que no entran: entonces la tarjeta entra entera."""
            _, arriba = tarjeta.compute_bounds(charla)
            total = arriba.get_height()
            entera = arriba.get_y() >= 0 and arriba.get_y() + total <= charla.get_height()
            _, ultima = lista._etiquetas[hasta - 1].compute_bounds(lista.get_child())  # noqa: SLF001
            fondo = ultima.get_y() + ultima.get_height()
            self.comprobar(
                entera and (lista.get_height() >= fondo or lista.get_height() >= (
                    charla.get_height() - (total - lista.get_height()) - 42)),
                f"se leen las primeras {hasta} (o las que entran) y la tarjeta entra entera "
                f"con sus botones: lista de {lista.get_height()} px, las {hasta} ocupan "
                f"{fondo:.0f}, la charla {charla.get_height()} px, tarjeta de {total} px "
                f"desde {arriba.get_y():.0f}",
            )  # fmt: skip

        self.comprobar(renglones >= 2, f"cada tarea ocupa {renglones} renglones")
        entra(eleccion, lista, 10)
        self.captura(lote, "11-elegir-de-a-cuantas")
        _botones(eleccion)[1].emit("clicked")  # de a 10
        yield lambda: bool(de_tipo(lote, TarjetaDeConfirmacion))
        yield 0.3
        tarjeta = de_tipo(lote, TarjetaDeConfirmacion)[0]
        self.comprobar(
            not de_tipo(lote, TarjetaDeEleccion)
            and all(r in _textos(tarjeta) for r in rutas[:10])
            and rutas[10] not in _textos(tarjeta),
            "de a 10: la contraseña es para las primeras 10, todas a la vista",
        )
        diez = next(w for w in _descendientes(tarjeta) if isinstance(w, _ListaDeAcciones))
        yield 0.3
        entra(tarjeta, diez, 10)
        self.captura(lote, "12-contrasena-de-10")
        tarjeta._campo.set_text("2020")  # noqa: SLF001
        tarjeta._autorizar()  # noqa: SLF001
        yield (
            lambda: (
                len(self.papelera.movidos) >= antes + 10
                and bool(de_tipo(lote, TarjetaDeConfirmacion))
            )
        )
        yield 0.3
        segunda = de_tipo(lote, TarjetaDeConfirmacion)[0]
        self.comprobar(
            all(r in _textos(segunda) for r in rutas[10:]),
            "después de 10 hechas, otra contraseña para las 2 que faltan",
        )
        segunda._campo.set_text("2020")  # noqa: SLF001
        segunda._autorizar()  # noqa: SLF001
        yield lambda: lote.charla.estado is Estado.LISTA
        yield 0.3
        self.comprobar(
            self.papelera.movidos[antes:] == rutas and len(de_tipo(lote, LineaDeAccion)) == 12,
            "las 12 se hicieron, una vez cada una, y cada una quedó en la charla",
        )
        self.captura(lote, "13-lote-hecho")
        lote.saliendo = True
        lote.charla.sin_guardar = False
        lote.close()
        yield 0.3

        # Arrancó con la sesión (`--segundo-plano`): la ventana nunca se mostró.
        # La llaman con un pedido: tiene que aparecer (25/09/2026).
        print("Ventana que arrancó escondida", flush=True)
        escondida = self.nueva_ventana(((["Hola."], None),), presentar=False)
        yield 0.3
        escondida._al_despertar()  # noqa: SLF001
        escondida.recibir_dictado("hola")
        yield 0.8
        self.comprobar(
            escondida.get_visible() and escondida.get_mapped(),
            "arrancó escondida y la llaman con un pedido: aparece",
        )
        escondida.saliendo = True
        escondida.charla.sin_guardar = False
        escondida.close()
        yield 0.3


def _suspendida(ventana: Gtk.Window) -> bool:
    """Minimizada: GNOME la marca suspendida (no la dibuja)."""
    superficie = ventana.get_surface()
    if not isinstance(superficie, Gdk.Toplevel):
        return False
    return bool(
        superficie.get_state() & (Gdk.ToplevelState.MINIMIZED | Gdk.ToplevelState.SUSPENDED)
    )


def _descendientes(widget: Gtk.Widget) -> Iterator[Gtk.Widget]:
    hijo = widget.get_first_child()
    while hijo is not None:
        yield hijo
        yield from _descendientes(hijo)
        hijo = hijo.get_next_sibling()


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


def _dialogo(ventana: Gtk.Window) -> Any:
    return ventana.get_visible_dialog()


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
