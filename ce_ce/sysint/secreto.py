"""Leer la contraseña en la terminal mostrando un «•» por cada dígito.

`getpass` no muestra nada al teclear, y en la primera prueba eso se confundió
con «no me deja escribir». Peor: con el teclado numérico y Bloq Num apagado,
cada tecla manda una secuencia de flecha (`ESC [ B`, `ESC [ 2 ~`…) que `getpass`
entrega tal cual, invisible, y la contraseña «incorrecta» no tenía explicación.

Acá sólo se aceptan dígitos, cada uno se ve como «•», y las secuencias de
escape se descartan pero se recuerdan, para poder avisar de Bloq Num.
"""

from __future__ import annotations

import os
import sys
import termios
import tty
from dataclasses import dataclass

_ESC = "\x1b"
_BORRAR = ("\x7f", "\x08")
_FIN = ("\r", "\n")
_CANCELAR = ("\x03", "\x04")  # Ctrl+C, Ctrl+D
MARCA = "•"


@dataclass
class Lectura:
    digitos: str = ""
    # Hubo teclas que no son dígitos: flechas, teclado numérico sin Bloq Num, letras.
    hubo_otras_teclas: bool = False
    terminada: bool = False
    cancelada: bool = False


class LectorDeSecreto:
    """La lógica, separada de la terminal para poder probarla."""

    def __init__(self) -> None:
        self.lectura = Lectura()
        self._en_escape = False
        self._escape_largo = False

    def tecla(self, caracter: str) -> str:
        """Procesa un carácter y devuelve lo que hay que mostrar en pantalla."""
        lectura = self.lectura
        if self._en_escape:
            # ESC [ … termina en una letra o en «~»; ESC O x es de un solo carácter.
            if not self._escape_largo and caracter in "[O":
                self._escape_largo = True
                return ""
            if not self._escape_largo or caracter.isalpha() or caracter == "~":
                self._en_escape = False
            return ""
        if caracter == _ESC:
            self._en_escape, self._escape_largo = True, False
            lectura.hubo_otras_teclas = True
            return ""
        if caracter in _FIN:
            lectura.terminada = True
            return "\r\n"
        if caracter in _CANCELAR:
            lectura.cancelada = lectura.terminada = True
            return "\r\n"
        if caracter in _BORRAR:
            if lectura.digitos:
                lectura.digitos = lectura.digitos[:-1]
                return "\b \b"
            return ""
        if caracter in "0123456789":
            lectura.digitos += caracter
            return MARCA
        lectura.hubo_otras_teclas = True
        return ""


def leer_secreto(indicacion: str) -> Lectura:
    """Lee de la terminal. Sin terminal (un pipe), cae a una línea común."""
    try:
        descriptor = os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
    except OSError:
        linea = sys.stdin.readline()
        digitos = linea.strip()
        return Lectura(
            digitos=digitos if digitos.isascii() and digitos.isdigit() else "",
            hubo_otras_teclas=not (digitos.isascii() and digitos.isdigit()),
            terminada=True,
            cancelada=not linea,
        )

    lector = LectorDeSecreto()
    anterior = termios.tcgetattr(descriptor)
    try:
        os.write(descriptor, indicacion.encode())
        tty.setraw(descriptor)
        while not lector.lectura.terminada:
            crudo = os.read(descriptor, 64)
            if not crudo:
                lector.lectura.cancelada = lector.lectura.terminada = True
                break
            for caracter in crudo.decode("utf-8", "replace"):
                mostrar = lector.tecla(caracter)
                if mostrar:
                    os.write(descriptor, mostrar.encode())
                if lector.lectura.terminada:
                    break
    finally:
        termios.tcsetattr(descriptor, termios.TCSADRAIN, anterior)
        os.close(descriptor)
    return lector.lectura
