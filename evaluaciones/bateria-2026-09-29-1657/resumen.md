# Batería de Ce.Ce por perfil de energía — bateria-2026-09-29-1657

Watts por encima del reposo de cada perfil (y el total entre paréntesis); abajo de cada uno, cuánto tarda. Batería de 38 Wh. Una tanda de ~40-80 s por medición: ±0,5 W de ruido.

| Medición | Ahorro | Equilibrado | Rendimiento |
|---|---|---|---|
| **Reposo** | **8,4 W** (~4,5 h) | **8,2 W** (~4,6 h) | **8,2 W** (~4,7 h) |
| un núcleo al 100 % | +2,4 W (10,7) | +4,4 W (12,6) | +4,4 W (12,5) |
| ollama: cargar el modelo | +7,4 W (15,8)<br>carga en 8,4 s | +7,5 W (15,8)<br>carga en 5,5 s | +7,5 W (15,6)<br>carga en 5,4 s |
| ollama: escribiendo respuestas | +17,6 W (25,9)<br>7,6 tokens/s, ~9 s por respuesta | +16,8 W (25,0)<br>6,5 tokens/s, ~11 s por respuesta | +16,5 W (24,7)<br>6,5 tokens/s, ~10 s por respuesta |
| ollama: cargado, sin hacer nada | +3,7 W (12,1) | +3,6 W (11,8) | +4,1 W (12,3) |
| whisper small: transcribir | +7,2 W (15,6)<br>3,4 s por frase | +6,8 W (15,0)<br>3,4 s por frase | +6,9 W (15,1)<br>3,6 s por frase |
| whisper base: transcribir | +6,0 W (14,3)<br>1,4 s por frase | +6,7 W (14,9)<br>1,3 s por frase | +6,5 W (14,7)<br>1,4 s por frase |
| piper: generar la voz | +5,9 W (14,2)<br>8,7 × más rápido que el habla | +6,1 W (14,3)<br>9,7 × más rápido que el habla | +6,2 W (14,3)<br>9,1 × más rápido que el habla |
| escucha continua, en silencio | +0,6 W (9,0) | +0,7 W (8,9) | +0,8 W (9,0) |
| whisper tiny: transcribir | +5,1 W (13,5)<br>1,0 s por frase | +5,9 W (14,1)<br>0,8 s por frase | +5,9 W (14,0)<br>0,9 s por frase |
| whisper medium: transcribir | +6,9 W (15,3)<br>9,5 s por frase | +6,9 W (15,1)<br>9,4 s por frase | +6,8 W (14,9)<br>9,6 s por frase |
| voz a una salida muda | +0,1 W (8,4) | +0,3 W (8,5) | +0,4 W (8,5) |
| voz por los parlantes | +0,3 W (8,7) | +0,5 W (8,7) | +0,5 W (8,6) |
| escucha continua con cancelación de eco | +1,5 W (9,8) | +1,7 W (9,9) | +1,8 W (10,0) |
| escucha con eco, y Cece hablando | +1,8 W (10,1) | +1,9 W (10,2) | +2,2 W (10,3) |
| internet: un pedido por segundo | +0,4 W (8,8) | +0,0 W (8,3) | +0,4 W (8,6) |
| google: «¿qué tengo esta semana?» cada 2 s | +0,1 W (8,5) | -0,0 W (8,2) | +0,5 W (8,7) |
| ventana abierta, sin hacer nada | +0,4 W (8,8) | -0,1 W (8,1) | +0,1 W (8,3) |
| ventana mostrando una respuesta que llega | +1,5 W (9,9) | +1,5 W (9,8) | +1,8 W (10,0) |
