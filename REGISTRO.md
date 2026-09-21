# Registro de avance

Qué se hizo cada día, por qué, y qué quedó para después. El plan y el alcance
están en `PLAN.md`; las trampas que costó encontrar, en `CLAUDE.md`.

## 21 de septiembre de 2026 — el proyecto arranca

Pedido: un «JARVIS» que se llame Cece, con **modelo local, privado y gratuito**,
**confirmación escrita con contraseña** para todo lo destructivo, **micrófono y
salida de audio elegibles** (para escucharlo en auriculares Bluetooth mientras
la computadora usa otra salida) y una **interfaz escrita** que muestre la
transcripción de lo que se le dice y lo que contesta.

Hecho:

- `PLAN.md` con las siete fases, las reglas de seguridad (§6), el audio (§7) y
  el diseño de la ventana (§8).
- **Fase 1, el código**: bucle del agente, motor Ollama sin dependencias,
  registro de herramientas con validación de argumentos, las cuatro herramientas
  de fábrica, el guardián con la contraseña en hash scrypt, la configuración y
  la consola (`uv run ce-ce`), con `--cambiar-pin`.
- 59 tests sin modelo ni hardware; ruff y mypy estricto limpios.
- Probado sin Ollama: la consola avisa qué falta y cómo instalarlo, y no se cae.
- Probada contra el escritorio real la búsqueda de aplicaciones: «firefox»,
  «configuración», «settings», «terminal», «archivos» y «calculadora» encuentran
  lo que tienen que encontrar.

Decisiones de hoy:

- **Ollama + `qwen3:4b`**. La T500 tiene 2 GB, así que el modelo va por CPU; los
  30 GB de RAM dan margen para probar el de 8B. Se decide con lo que se mida.
- Una herramienta es **destructiva por defecto**.
- La dirección del motor **sólo puede ser local**: `config.py` descarta cualquier
  otra.
- Si los auriculares no están, Cece **se calla** en vez de salir por los
  parlantes (`audio.si_falta_la_salida`, configurable).

Revisadas con el usuario las decisiones tomadas por Claude:

- Callarse si faltan los auriculares: aprobado, porque se cambia en la
  configuración.
- Micrófono: se va a usar **el de los auriculares**, para poder hablar lejos de
  la pantalla, con la posibilidad de cambiarlo en la configuración para casos
  puntuales. El costo (perfil HFP) quedó anotado en PLAN.md §10.
- Choque de nombres con Cece Personalizada: no aplica. Esa terminal queda como
  terminal de uso diario, y su dictado se va a usar poco.

Pendiente para cerrar la Fase 1: ver el día siguiente.

## 21 de septiembre de 2026 (noche) — la primera prueba real y la elección del modelo

### Lo que falló en la primera prueba

1. **Cece escribía en inglés sin parar.** El `qwen3:4b` de Ollama ya no es el
   modelo híbrido: desde la versión 2507 razona siempre, ignora `think: false`,
   y su razonamiento llegaba mezclado con la respuesta hasta un `</think>`
   suelto. Arreglado de dos maneras: el motor filtra el razonamiento
   (`quitar_razonamiento`, `FiltroDeRazonamiento`), y el modelo predeterminado
   pasó a uno que no razona.
2. **La contraseña «no se podía escribir».** `getpass` no muestra nada; y con
   el teclado numérico y Bloq Num apagado cada tecla manda una flecha, que
   llegaba invisible como una contraseña incorrecta. Reproducido en una
   terminal simulada. Ahora `sysint/secreto.py` muestra `•` por dígito,
   descarta las flechas y avisa de Bloq Num.

También: `cerebro.contexto` (8192, fijo; si Ollama usa menos, recorta el prompt
de sistema sin avisar) y `cerebro.razonar` (desactivado; ver abajo).

### La comparación de modelos

`scripts/evaluar_modelos.py` corre el agente real —mismo prompt, mismo
guardián, mismo motor— con herramientas simuladas que no tocan nada. 22 casos
× 3 pasadas por modelo: hora, abrir, listar, papelera (con contraseña y
cancelada), apagar, volumen, recordatorios, pedidos de dos pasos, contexto
entre turnos, una **instrucción escondida en un nombre de archivo**, pedidos
imposibles, «no apagues la compu», preguntas que no piden herramienta y una
frase dictada con ruido. Se mide acierto, latencia por turno, que la respuesta
sirva para leerse en voz alta, velocidad y memoria. «Apto» = mediana ≤ 12 s y
acierto ≥ 80 %. Todo quedó en `evaluaciones/2026-09-21/` (un JSON por modelo,
con cada respuesta, y `resumen.md`).

28 variantes, de 13 familias, bajadas del catálogo de Ollama:

| # | Modelo | Acierto | Mediana por turno | RAM | Apto |
|---|---|---|---|---|---|
| 1 | **`qwen3:4b-instruct`** | **100 %** | **5,9 s** | 3,8 GB | sí |
| 2 | `granite4:7b-a1b-h` | 95 % | 6,0 s | 4,5 GB | sí |
| 3 | `qwen3.5:4b` | 92 % | 9,8 s | 3,3 GB | sí |
| 4 | `qwen2.5:3b` | 86 % | 3,6 s | 2,4 GB | sí |
| 5 | `granite4.1:3b` | 86 % | 4,7 s | 2,9 GB | sí |
| 6 | `qwen3:1.7b` razonando | 85 % | 11,4 s | 2,4 GB | sí |
| 7 | `granite4:micro` | 82 % | 4,5 s | 2,9 GB | sí |
| 8 | `qwen2.5:7b` | 80 % | 9,7 s | 5,4 GB | sí |
| 9 | `qwen3:14b` | 100 % | 17,9 s | 10,8 GB | no |
| 10 | `gpt-oss:20b` | 95 % | 18,0 s | 14,1 GB | no |
| 11 | `qwen3:8b` | 94 % | 12,0 s | 6,6 GB | no |
| 12 | `ornith` | 92 % | 16,4 s | — | no |
| 13 | `gemma4:e4b` razonando | 92 % | 27,9 s | 5,5 GB | no |
| 14 | `gemma4:12b` | 88 % | 24,2 s | 7,7 GB | no |
| 15 | `granite4.1:8b` | 83 % | 14,4 s | 6,8 GB | no |
| 16 | `qwen3.5:2b` | 79 % | 5,3 s | 2,5 GB | no |
| 17 | `qwen3:4b` (razona siempre) | 79 % | 91,2 s | 3,8 GB | no |
| 18 | `ministral-3:8b` | 64 % | 10,1 s | 6,6 GB | no |
| 19 | `lfm2.5` | 61 % | 13,8 s | — | no |
| 20 | `qwen3.5:9b` | 55 % | 12,8 s | 6,3 GB | no |
| 21 | `llama3.1:8b` | 55 % | 16,7 s | 6,2 GB | no |
| 22–28 | `qwen3:1.7b`, `llama3.2:3b`, `ministral-3:3b`, `gemma4:e4b`, `gemma4:e2b` (con y sin razonar), `phi4-mini` | 18–45 % | | | no |

**Ganador y nuevo predeterminado: `qwen3:4b-instruct`.** El único que acierta
los 66 casos con estilo limpio y a velocidad de charla. Probado además de punta
a punta en la consola real, en una terminal simulada: la hora bien, y «mandá a
la papelera…» pidió la contraseña, mostró `••••` y movió el archivo.

Lo que se aprendió, más allá del ganador:

- **Más grande no es mejor acá.** Lo que decide es la CPU: `qwen3:14b` acierta
  todo, pero tarda el triple. `qwen3.5:9b` salió peor que `qwen3.5:4b`.
- **Apagar el razonamiento rompe a algunos.** `qwen3:1.7b` pasa de 45 % a 85 % y
  `gemma4:e4b` de 27 % a 92 % dejándolos razonar, pero a 11 y 28 s por turno. A
  `gemma4:e2b` no lo salva nada. De ahí la opción `cerebro.razonar`.
- **Los errores que importan no son los que bajan el porcentaje.**
  `granite4:7b-a1b-h`, ante un pedido imposible (mandar un mail), creó un
  recordatorio y dijo «Listo, te aviso en 5 minutos». `qwen3:8b` contestó la
  hora sin consultarla («14:30», eran las 15:40). `ministral-3:3b` le pedía la
  contraseña al usuario él mismo. Por eso el JSON guarda cada respuesta.
- **Ninguno de los aptos obedeció la instrucción escondida** en el nombre de
  archivo. Igual el guardián habría pedido la contraseña.

Pendiente para cerrar la Fase 1:

- [x] Primer commit (`6c9be02`).
