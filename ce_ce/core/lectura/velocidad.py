"""La velocidad con la que se lee.

Cuidado con el sentido: Piper no recibe una velocidad sino un `length_scale`,
que **estira la duración** de cada sonido. Es decir, su número va al revés que
el que se muestra: 1,5 de `length_scale` es hablar más lento, no más rápido. La
conversión se hace acá, una sola vez, para no repartir la confusión.
"""

from __future__ import annotations

# 1,0 es la velocidad con la que la voz fue grabada; se arranca algo más lento
# porque para seguir lo que dice Cece mientras se trabaja resulta más cómodo.
VELOCIDAD_NORMAL = 1.0
VELOCIDAD_POR_DEFECTO = 0.8
VELOCIDAD_MINIMA = 0.5
VELOCIDAD_MAXIMA = 2.0
PASO_DE_VELOCIDAD = 0.1


def escalar_velocidad(velocidad: float, pasos: int) -> float:
    """Sube o baja la velocidad, sin salirse de lo que se entiende.

    Los topes no son decorativos: por debajo del mínimo la voz arrastra tanto
    que cuesta seguirla, y por encima del máximo Piper devuelve un audio
    atropellado en el que las frases largas se pierden.
    """
    nueva = velocidad + pasos * PASO_DE_VELOCIDAD
    return max(VELOCIDAD_MINIMA, min(VELOCIDAD_MAXIMA, round(nueva, 2)))


def length_scale_de(velocidad: float) -> float:
    """Traduce la velocidad al parámetro que espera Piper, que es su inversa."""
    if velocidad <= 0:
        return 1.0
    return round(1.0 / velocidad, 4)


def etiqueta(velocidad: float) -> str:
    """Cómo se muestra: «1,2×», con coma decimal."""
    return f"{velocidad:.1f}×".replace(".", ",")
