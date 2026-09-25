"""El doble clic de verdad sobre las barras de Cece (25/09/2026). Mueve el mouse.

    uv run python scripts/prueba_doble_clic.py

Necesita `ydotoold` andando y **un clic** del usuario en la ventana de prueba
cuando aparece la notificación: GNOME abre detrás de la que se está usando a
una ventana que nadie pidió, y ahí el puntero no le llega.

La ventana arranca maximizada: cubre la pantalla, así el puntero cae adentro
sin saber dónde está (Wayland no dice dónde está una ventana). Un doble clic
que llega a un asa la **restaura**: así se ve si se escapó. Antes, un control:
la misma ventana sin los bloqueos se TIENE que restaurar; si no, la prueba no
sirve y no sigue. Nunca hace clic si el puntero no llegó al punto.

Por qué existe: `prueba_ventana.py` sólo puede mirar que los bloqueos estén
puestos, y tres veces estuvieron puestos y el doble clic se escapaba igual
(la última, por la caja de escribir vacía).
"""

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import prueba_ventana as pv  # noqa: E402  (carpetas XDG temporales y dconf de mentira)
from gi.repository import Graphene  # noqa: E402

from ce_ce.ui import barras  # noqa: E402

Gtk, Gdk = pv.Gtk, pv.Gdk
ENTORNO = {**os.environ, "YDOTOOL_SOCKET": f"/run/user/{os.getuid()}/.ydotool_socket"}


class Puntero:
    """Dónde está el puntero dentro de la ventana, y si está adentro."""

    def __init__(self, ventana):
        self.x, self.y, self.adentro = 0.0, 0.0, False
        control = Gtk.EventControllerMotion()
        control.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        control.connect("enter", self._mover)
        control.connect("motion", self._mover)
        control.connect("leave", lambda _c: setattr(self, "adentro", False))
        ventana.add_controller(control)

    def _mover(self, _c, x, y):
        self.x, self.y, self.adentro = x, y, True


def ydotool(*args):
    subprocess.run(["ydotool", *args], check=True, capture_output=True, env=ENTORNO)


def quitar_bloqueos(ventana):
    for w in [ventana, *pv._descendientes(ventana)]:
        controles = w.observe_controllers()
        for c in [controles.get_item(i) for i in range(controles.get_n_items())]:
            if c.get_name() in (barras.NOMBRE, barras.NOMBRE_DESPUES):
                w.remove_controller(c)


def poner_bloqueos(ventana):
    for barra in ventana._barras:
        barras.sin_maximizar_con_doble_clic(barra)
    barras.atrapar_en_asas(ventana)


class PruebaReal(pv.Prueba):
    def recorrido(self):
        ventana = self.nueva_ventana()
        self.puntero = Puntero(ventana)
        ventana.maximize()
        yield 1.0
        subprocess.run(
            ["notify-send", "-u", "critical", "Prueba de Cece",
             "Hacé UN clic en la ventana de Cece de prueba y soltá el mouse."],
            check=False,
        )  # fmt: skip
        for _ in range(120):
            if ventana.is_active():
                break
            yield 0.5
        if not ventana.is_active():
            print("La ventana nunca tuvo foco: no sigo.", flush=True)
            return
        yield 1.0
        asa = ventana._barras[1].get_parent()
        while not isinstance(asa, Gtk.WindowHandle):
            asa = asa.get_parent()
        margen = ("el margen de la barra de escribir", asa, 0.5, 0.08)

        quitar_bloqueos(ventana)
        for nombre, widget, fx, fy in (
            margen,
            ("el título de la cabecera", ventana._titulo, 0.5, 0.3),
        ):
            escapo = yield from self.doble_clic(ventana, widget, fx, fy)
            self.comprobar(escapo is True, f"CONTROL sin bloqueo, en {nombre}: se restaura")
            if escapo is not True:
                print("El control no dio: la prueba no sirve, no sigo.", flush=True)
                return
        poner_bloqueos(ventana)
        yield 0.3

        for nombre, widget, fx, fy in (
            margen,
            ("el margen de la barra de escribir, abajo", asa, 0.5, 0.92),
            ("el margen de la barra de escribir, a la izquierda", asa, 0.005, 0.5),
            ("la caja de escribir vacía", ventana._texto, 0.5, 0.5),
            ("el título de la cabecera", ventana._titulo, 0.5, 0.3),
        ):
            escapo = yield from self.doble_clic(ventana, widget, fx, fy)
            self.comprobar(escapo is False, f"con bloqueo, en {nombre}: no se restaura")

        buffer = ventana._texto.get_buffer()
        buffer.set_text("palabra")
        yield 0.3
        escapo = yield from self.doble_clic(ventana, ventana._texto, 0.08, 0.5)
        limites = buffer.get_selection_bounds()
        elegido = buffer.get_text(*limites, False) if limites else ""
        self.comprobar(
            escapo is False and elegido == "palabra",
            f"con texto, el doble clic selecciona la palabra ({elegido!r}) y no se restaura",
        )
        buffer.set_text("")
        ventana.saliendo = True
        ventana.charla.sin_guardar = False
        ventana.close()
        yield 0.5

    def doble_clic(self, ventana, widget, fx, fy):
        """True: se restauró (el doble clic llegó a un asa). None: el puntero no
        llegó al punto, y no se hizo clic."""
        if not ventana.is_maximized():
            ventana.maximize()
            yield 1.0
        puntero = self.puntero
        if not puntero.adentro:
            monitor = Gdk.Display.get_default().get_monitors().get_item(0).get_geometry()
            ydotool(
                "mousemove", "-a", "-x", str(monitor.width // 2), "-y", str(monitor.height // 2)
            )
            yield 0.5
        ok, punto = widget.compute_point(
            ventana, Graphene.Point().init(widget.get_width() * fx, widget.get_height() * fy)
        )
        # El movimiento relativo tiene aceleración: se corrige de a pasos.
        for _ in range(30):
            if not puntero.adentro:
                break
            dx, dy = punto.x - puntero.x, punto.y - puntero.y
            if abs(dx) < 2 and abs(dy) < 2:
                break
            paso = 0.5 if max(abs(dx), abs(dy)) > 30 else 1.0
            ydotool("mousemove", "-x", str(round(dx * paso)), "-y", str(round(dy * paso)))
            yield 0.15
        dx, dy = punto.x - puntero.x, punto.y - puntero.y
        if not ok or not puntero.adentro or abs(dx) > 3 or abs(dy) > 3:
            print(f"    no llegué (faltan {dx:.0f},{dy:.0f}): no hago clic", flush=True)
            return None
        ydotool("click", "-r", "2", "-D", "40", "0xC0")
        yield 1.2
        return not ventana.is_maximized()


def main() -> int:
    prueba = PruebaReal(Path("/tmp/ce-ce-capturas"), "claro")
    prueba.app.run([sys.argv[0]])
    if prueba.fallas:
        print(f"\n{len(prueba.fallas)} de {prueba.pasos} comprobaciones fallaron.")
        return 1
    print(f"\n{prueba.pasos} comprobaciones, todas bien.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
