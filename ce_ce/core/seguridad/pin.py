"""La contraseña numérica que autoriza las acciones destructivas.

Se guarda como hash scrypt, nunca en claro: ni en la configuración ni acá. Hay
que ser honesto con lo que eso protege: cuatro dígitos se prueban todos en
segundos, así que el hash evita que la contraseña quede a la vista en un TOML o
en un `grep`, no que alguien con acceso al archivo la adivine. La protección de
verdad es que la pida la interfaz escrita y que el modelo nunca la vea
(PLAN.md §6).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

_PREFIJO = "scrypt"
# Parámetros de scrypt: unos 50 ms por intento en esta máquina. Más no suma nada
# con un espacio de claves tan chico, y menos se nota menos al escribirla mal.
_N = 2**14
_R = 8
_P = 1
_LARGO = 32

LARGO_MINIMO = 4
LARGO_MAXIMO = 12

# La contraseña acordada al crear el proyecto. Se cambia con `ce-ce --cambiar-pin`.
HASH_DE_FABRICA = (
    "scrypt$63656365323032367365677572696461"
    "$a30d958606b9c88706be4e8d687cbdb2843a7380c22299fdc106d19cc34cb0a4"
)


def es_pin_valido(pin: str) -> bool:
    """Sólo dígitos ASCII, entre 4 y 12. `isdigit()` solo aceptaría «²» o «٣»."""
    return LARGO_MINIMO <= len(pin) <= LARGO_MAXIMO and all(c in "0123456789" for c in pin)


def hashear(pin: str, sal: bytes | None = None) -> str:
    if not es_pin_valido(pin):
        raise ValueError(
            f"La contraseña tiene que ser numérica, de {LARGO_MINIMO} a {LARGO_MAXIMO} dígitos."
        )
    sal = sal if sal is not None else secrets.token_bytes(16)
    digesto = _derivar(pin, sal)
    return f"{_PREFIJO}${sal.hex()}${digesto.hex()}"


def es_hash_valido(guardado: str) -> bool:
    return _separar(guardado) is not None


def verificar(pin: str, guardado: str) -> bool:
    """Compara en tiempo constante. Un hash roto nunca autoriza nada."""
    partes = _separar(guardado)
    if partes is None or not es_pin_valido(pin):
        return False
    sal, esperado = partes
    return hmac.compare_digest(_derivar(pin, sal), esperado)


def _derivar(pin: str, sal: bytes) -> bytes:
    return hashlib.scrypt(pin.encode("ascii"), salt=sal, n=_N, r=_R, p=_P, dklen=_LARGO)


def _separar(guardado: str) -> tuple[bytes, bytes] | None:
    partes = guardado.split("$")
    if len(partes) != 3 or partes[0] != _PREFIJO:
        return None
    try:
        sal, digesto = bytes.fromhex(partes[1]), bytes.fromhex(partes[2])
    except ValueError:
        return None
    if not sal or len(digesto) != _LARGO:
        return None
    return sal, digesto
