# Comparación de modelos de dictado — 2026-09-22

12 frases × 2 voces sintéticas × 2 condiciones (limpio y con ruido a 20 dB). Energía: Discharging Not charging. «Error» es la tasa de palabras equivocadas (menos es mejor).

| Modelo | Error limpio | Error con ruido | Frases perfectas | Por frase (mediana) | Carga | Memoria |
|---|---|---|---|---|---|---|
| `tiny` | 31% | 35% | 12% | 0.9 s | 1.2 s | 155 MB |
| `base` | 26% | 32% | 17% | 1.4 s | 1.6 s | 213 MB |
| `small` | 24% | 23% | 29% | 3.4 s | 3.2 s | 560 MB |
| `medium` | 14% | 18% | 38% | 8.8 s | 8.0 s | 1617 MB |

## Ejemplos (voz de Cece, con ruido)

| Frase | `tiny` | `base` | `small` | `medium` |
|---|---|---|---|---|
| ¿Qué hora es? | Fierda es. | Quiera eso. | Quiera eso. | ¿Qué era eso? |
| Abrí la calculadora. | Abre la calculadora. | Abre la calculadora. | Abre la calculadora. | Abre la calculadora. |
| Mandá a la papelera el archivo prueba punto txt. | Mandar la papelera el archivo creo a punto de quiste. | manda la papelera al archivo grova punto de que estés | mandad la papelera al archivo prova.txt | Manda a la papelera el archivo prova.txt. |
| Creá un archivo en Descargas que diga hola que tal. | Crea un archivo en escargas que ha ido a pola que tal. | Cree a un archivo en escargas que ayuda por la que tal. | crea un archivo en descargas que ayuda a colar que tal | Crea un archivo en descargas que diga hola que tal. |
| ¿Qué hay en la carpeta de Documentos? | Quiera y en la carpeta de documentos. | Quiera ir a la capeta de documentos. | Quédate en la carpeta de documentos. | que hay en la carpeta de documentos. |
| Recordame en media hora que tengo que llamar a mamá. | Recordo a mi media, ahora te tengo que llamar a mamá. | recordame en media ahora que tengo que llamar a mamá | Recórdame en media hora que tengo que llamar a mamá. | Recuérdame en media hora que tengo que llamar a mamá. |
