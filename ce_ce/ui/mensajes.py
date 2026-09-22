"""Cada cosa que aparece en la charla: mensajes, acciones, avisos y la tarjeta.

La tarjeta de confirmación es la única que habla con la seguridad: muestra lo
que Cece quiere hacer —la frase la armó el código, no el modelo— y un campo de
contraseña que se teclea a mano. Lo que se escriba ahí no pasa por ningún otro
lado que `al_responder`.
"""

from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

from ce_ce import NOMBRE_ASISTENTE  # noqa: E402
from ce_ce.core.conversacion import Entrada, Origen  # noqa: E402
from ce_ce.core.seguridad.guardian import PedidoConfirmacion  # noqa: E402

# Ancho máximo de un mensaje, en caracteres. Más ancho se lee peor.
_ANCHO = 46

# Las teclas del teclado numérico con Bloq Num apagado: llegan como flechas e
# Inicio/Fin, y el campo de contraseña las ignora sin decir nada.
_NUMERICO_SIN_BLOQ_NUM = {
    Gdk.KEY_KP_Insert,
    Gdk.KEY_KP_End,
    Gdk.KEY_KP_Down,
    Gdk.KEY_KP_Page_Down,
    Gdk.KEY_KP_Left,
    Gdk.KEY_KP_Begin,
    Gdk.KEY_KP_Right,
    Gdk.KEY_KP_Home,
    Gdk.KEY_KP_Up,
    Gdk.KEY_KP_Page_Up,
}


def _hora(entrada: Entrada) -> str:
    return entrada.momento.strftime("%H:%M")


def _etiqueta(texto: str, *clases: str) -> Gtk.Label:
    etiqueta = Gtk.Label(
        label=texto,
        wrap=True,
        wrap_mode=Pango.WrapMode.WORD_CHAR,
        xalign=0,
        max_width_chars=_ANCHO,
        selectable=True,
    )
    for clase in clases:
        etiqueta.add_css_class(clase)
    return etiqueta


def _meta(icono: str | None, texto: str, alineacion: Gtk.Align) -> Gtk.Box:
    fila = Gtk.Box(spacing=4, halign=alineacion)
    fila.add_css_class("meta")
    if icono:
        fila.append(Gtk.Image.new_from_icon_name(icono))
    fila.append(Gtk.Label(label=texto))
    return fila


class MensajeDelUsuario(Gtk.Box):
    """A la derecha, con el origen: ⌨ escrito o 🎤 dictado tal como se entendió."""

    def __init__(self, entrada: Entrada) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=2, halign=Gtk.Align.END)
        dictado = entrada.origen is Origen.VOZ
        icono = "audio-input-microphone-symbolic" if dictado else "input-keyboard-symbolic"
        detalle = "Dicho" if dictado else "Escrito"
        self.append(_meta(icono, f"{detalle} · {_hora(entrada)}", Gtk.Align.END))
        burbuja = _etiqueta(entrada.texto, "burbuja", "burbuja-usuario")
        burbuja.set_halign(Gtk.Align.END)
        self.append(burbuja)


class MensajeDeCece(Gtk.Box):
    """A la izquierda. Se va llenando mientras el modelo escribe."""

    def __init__(self, entrada: Entrada | None = None) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=2, halign=Gtk.Align.START)
        momento = _hora(entrada) if entrada else GLib.DateTime.new_now_local().format("%H:%M")
        self.append(_meta(None, f"{NOMBRE_ASISTENTE} · {momento}", Gtk.Align.START))
        self._texto = entrada.texto if entrada else ""
        self._burbuja = _etiqueta(self._texto or "…", "burbuja", "burbuja-cece")
        self._burbuja.set_halign(Gtk.Align.START)
        self.append(self._burbuja)

    def agregar(self, fragmento: str) -> None:
        self._texto += fragmento
        self._burbuja.set_text(self._texto.lstrip())

    def terminar(self, texto: str) -> None:
        self._texto = texto
        self._burbuja.set_text(texto)

    @property
    def vacio(self) -> bool:
        return not self._texto.strip()


class LineaDeAccion(Gtk.Box):
    """Lo que Cece hizo, discreto; lo que no se hizo, tachado y con el motivo."""

    def __init__(self, entrada: Entrada) -> None:
        super().__init__(spacing=6, halign=Gtk.Align.START, margin_start=8)
        hecha = entrada.se_hizo
        icono = "object-select-symbolic" if hecha else "action-unavailable-symbolic"
        self.append(Gtk.Image.new_from_icon_name(icono))
        texto = GLib.markup_escape_text(entrada.texto)
        if not hecha:
            motivo = GLib.markup_escape_text(entrada.motivo)
            texto = f"<s>{texto}</s> — no se hizo ({motivo})"
        etiqueta = Gtk.Label(use_markup=True, label=texto, wrap=True, xalign=0)
        self.append(etiqueta)
        self.add_css_class("accion")
        if not hecha:
            self.add_css_class("accion-cancelada")


class Aviso(Gtk.Box):
    """Lo que dice el programa, no Cece: Ollama apagado, una respuesta cortada."""

    def __init__(self, entrada: Entrada) -> None:
        super().__init__(spacing=6, halign=Gtk.Align.CENTER)
        self.append(Gtk.Image.new_from_icon_name("dialog-information-symbolic"))
        self.append(_etiqueta(entrada.texto))
        self.add_css_class("aviso")


class Separador(Gtk.Box):
    def __init__(self, texto: str) -> None:
        super().__init__(spacing=8, margin_top=6, margin_bottom=6)
        self.add_css_class("separador")
        self.append(Gtk.Separator(hexpand=True, valign=Gtk.Align.CENTER))
        self.append(Gtk.Label(label=texto))
        self.append(Gtk.Separator(hexpand=True, valign=Gtk.Align.CENTER))


class TarjetaDeConfirmacion(Gtk.Box):
    """Pide la contraseña escrita para una acción destructiva."""

    def __init__(
        self, pedido: PedidoConfirmacion, al_responder: Callable[[str | None], None]
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add_css_class("card")
        self.add_css_class("tarjeta-confirmacion")
        self._al_responder = al_responder

        titulo = Gtk.Box(spacing=8)
        titulo.append(Gtk.Image.new_from_icon_name("dialog-warning-symbolic"))
        titulo.append(
            Gtk.Label(
                label=f"{NOMBRE_ASISTENTE} quiere hacer algo que no se puede deshacer",
                wrap=True,
                xalign=0,
            )
        )
        titulo.add_css_class("titulo")
        self.append(titulo)

        self._accion = _etiqueta(pedido.accion)
        self._accion.add_css_class("heading")
        self.append(self._accion)

        self._error = Gtk.Label(xalign=0, wrap=True, visible=False)
        self._error.add_css_class("error")
        self.append(self._error)

        fila = Gtk.Box(spacing=8)
        self._campo = Gtk.PasswordEntry(
            hexpand=True, placeholder_text="Contraseña", show_peek_icon=False
        )
        self._campo.connect("activate", lambda _c: self._autorizar())
        teclas = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        teclas.connect("key-pressed", self._al_apretar)
        self._campo.add_controller(teclas)
        fila.append(self._campo)

        self._cancelar = Gtk.Button(label="Cancelar")
        self._cancelar.connect("clicked", lambda _b: self._responder(None))
        fila.append(self._cancelar)

        self._boton = Gtk.Button(label="Autorizar")
        self._boton.add_css_class("destructive-action")
        self._boton.connect("clicked", lambda _b: self._autorizar())
        fila.append(self._boton)
        self.append(fila)

        self.actualizar(pedido)

    def actualizar(self, pedido: PedidoConfirmacion) -> None:
        """Un pedido nuevo para la misma acción: el intento anterior falló."""
        self._accion.set_text(pedido.accion)
        if pedido.hubo_error:
            quedan = pedido.intentos_restantes
            self._mostrar_error(
                f"Contraseña incorrecta. Queda{'n' if quedan > 1 else ''} {quedan} "
                f"intento{'s' if quedan > 1 else ''}."
            )
        self._habilitar(True)
        self._campo.set_text("")
        self.enfocar()

    def enfocar(self) -> None:
        self._campo.grab_focus()

    def _autorizar(self) -> None:
        texto = self._campo.get_text()
        if not texto:
            self._mostrar_error("Escribí la contraseña, o tocá Cancelar.")
            return
        if not all(c in "0123456789" for c in texto):
            # No se manda: no tiene sentido gastar un intento en algo que no es un número.
            self._mostrar_error("La contraseña es sólo de números.")
            self._campo.set_text("")
            return
        self._responder(texto)

    def _responder(self, texto: str | None) -> None:
        self._habilitar(False)
        self._al_responder(texto)

    def _habilitar(self, si: bool) -> None:
        for widget in (self._campo, self._boton, self._cancelar):
            widget.set_sensitive(si)

    def _mostrar_error(self, texto: str) -> None:
        self._error.set_text(texto)
        self._error.set_visible(True)

    def _al_apretar(self, _control, tecla: int, _codigo: int, _estado) -> bool:
        if tecla == Gdk.KEY_Escape:
            self._responder(None)
            return True
        if tecla in _NUMERICO_SIN_BLOQ_NUM:
            self._mostrar_error("El teclado numérico está sin Bloq Num: prendelo para escribir.")
        return False
