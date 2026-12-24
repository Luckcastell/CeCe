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

## 21 de septiembre de 2026 (tarde) — la Fase 2, la ventana

`uv run ce-ce` abre ahora la ventana de charla (la consola, con `--consola`).
Lo nuevo en el core, sin GTK y con tests: `charla.py` (junta agente,
transcripción e historial y deja cortar), `historial.py` (SQLite) y
`seguridad/puente.py` (la contraseña cruzando del hilo de la interfaz al del
agente). En la interfaz: burbujas con el origen ⌨/🎤 y la hora, la respuesta
escribiéndose en vivo, la línea de cada acción (tachada si no se hizo, con el
motivo), la tarjeta de contraseña con `Gtk.PasswordEntry` (avisa si hay letras
sin gastar un intento, y si el teclado numérico está sin Bloq Num), cortar con
Esc, «Nueva charla» con Ctrl+N, y las charlas anteriores atenuadas arriba.

Al abrir, el modelo se precarga con el prompt en segundo plano: la primera
pregunta no paga los ~5 s de leerlo, y si Ollama no responde se avisa en el acto.

Probado: 89 tests, `scripts/prueba_ventana.py` (23 comprobaciones sobre la
ventana de verdad, en tema claro y oscuro, con capturas) y de punta a punta con
`qwen3:4b-instruct`: la hora en 4,5 s; «mandá a la papelera…» mostró la tarjeta
en 3,4 s y, con la contraseña, movió el archivo.

Lo que apareció probando, ya arreglado:

- Una acción autorizada que falla figuraba con ✓. Ahora queda tachada con el
  motivo («no se hizo (falló: …)»), también en el historial (columna nueva,
  con migración para bases viejas).
- Las acciones inofensivas se mostraban con el nombre técnico
  (`fecha_y_hora()`); ahora cada herramienta se describe en castellano.
- La caja para escribir medía el doble de lo necesario y la sugerencia quedaba
  desalineada del cursor (ver CLAUDE.md, «Trampas»).
- Con Ce.Ce abierto, las pruebas le pasaban el control a esa ventana.

### La primera prueba a mano, y lo que destapó

Probando la ventana aparecieron cinco problemas; ninguno lo agarraban los tests:

1. **Desplazarse era raro, y Page Up/Down no hacían nada.** Las teclas le
   llegaban a la caja de texto, que tiene el foco. Ahora mueven la charla. Y el
   seguimiento de lo último que llega sólo se apaga si la persona sube, nunca
   por un desplazamiento de la propia ventana.
2. **«Creá un archivo» → «voy a crear el archivo…», y nada.** No existía
   ninguna herramienta para crear archivos, y el modelo, en vez de decirlo,
   prometía. Se sumaron `crear_archivo` (nunca sobrescribe; sólo en la carpeta
   personal y nunca en algo oculto, porque un archivo en `~/.config/autostart`
   se ejecutaría solo) y `leer_archivo`.
3. **«Eliminá el archivo» no lo conectaba con la papelera.** La descripción de
   la herramienta y el prompt ahora dicen que borrar es mandar a la papelera.
4. **Con el archivo restaurado, contestaba de memoria («ya lo mandé»).** El
   prompt le pide volver a mirar siempre.
5. **Prometía en vez de hacer** («Voy a abrir la calculadora para vos.»).

El primer intento de prompt, que prohibía justamente esas frases, empeoró
«abrir» de 3/4 a 0/4. Midiendo tres versiones contra tres pedidos, la que ganó
(12/12) es «primero actuás y después contás». Y como un modelo de 4B no siempre
obedece, `agente.promete()` detecta en código la promesa sin herramienta y le
insiste una vez, sin que se vea en la charla.

A la evaluación se le sumaron esos cinco casos (crear, eliminar, sin promesas,
archivo restaurado, volver a mirar). Resultado, `evaluaciones/2026-09-21-tarde/`:

| | Casos | Acierto | Mediana por turno |
|---|---|---|---|
| Anoche | 22 × 3 | 100 % | 5,9 s |
| Primer prompt nuevo | 27 × 3 | 89 % (abrir 0 %, releer 0 %) | 7,1 s |
| **Prompt final + insistencia** | 27 × 3 | **100 %** | 7,4 s |

Dos veces el que estaba mal era el simulador de la evaluación, no Cece: una
carpeta simulada sin el archivo que se pedía borrar hacía que Cece, prudente,
dijera que no lo encontraba.

### La segunda prueba a mano: todavía no

Crear, leer y eliminar anduvieron. Lo que falló, con el archivo restaurado **sin
avisarle a Cece** (el caso de la tarde lo avisaba, y por eso pasaba):

- Contestó de memoria «ya estaba en la papelera» sin mirar; después miró, vio
  el archivo, y aun así no lo borró («no se eliminó porque ya estaba en la
  papelera»).
- Creyó que necesitaba permiso escrito en la charla («no puedo eliminar sin que
  el usuario confirme») y no se destrabó ni con «te confirmo que lo elimines».
- Al crear, agregó texto: «Hola que tal como te va?» en vez de «hola que tal».

Arreglos, los tres en código porque el prompt solo no alcanzaba:

1. **Los resultados de herramientas de pedidos anteriores le llegan al modelo
   marcados** («Resultado de un pedido anterior. La computadora pudo
   cambiar…»). El historial propio no se toca.
2. **Cada herramienta declara con qué pedidos se la invoca** (`disparadores`:
   «eliminá», «borralo», «mandalo a la papelera»…). Si se la pidió así y el
   modelo cerró el turno sin llamarla, se le insiste una vez. La contraseña
   sigue siendo la barrera: un falso positivo sólo muestra la tarjeta.
3. El prompt dice que una acción con contraseña igual se llama (la pide el
   programa en pantalla) y que al crear se escribe exactamente lo pedido.

Además, la línea de «Crear el archivo…» muestra lo que se escribió: el modelo a
veces convierte «hola que tal» en «holas que tal» (2 de cada 8 veces; bajar la
temperatura a 0,1 no lo cambia de forma medible: 7/8 contra 6/8).

Evaluación con los casos nuevos (restaurado sin aviso, «te confirmo», crear sin
comillas), `evaluaciones/2026-09-21-tarde/`: **88/90 (97,8 %)**; las dos fallas
son el «holas». Restaurado sin aviso y «te confirmo», 3/3.

**La latencia de esa corrida (13,1 s de mediana) no es comparable**: la
notebook estaba a batería, con la CPU a ~1 GHz. Desglosado, leer el prompt
tarda 0,2 s (está en caché) y escribir va a 5,5 tokens/s, contra ~15 enchufada.
A batería, Cece tarda el triple.

### La tercera prueba a mano, y las charlas guardadas

Anduvo el borrado repetido. Quedaban dos cosas, ya arregladas:

- **La tarjeta de la contraseña mandaba la vista arriba de todo.** No se pudo
  reproducir en la prueba automática (ni con el arreglo quitado), así que se
  atacó por los dos lados: el `Viewport` ya no sigue al foco, y al aparecer la
  tarjeta la ventana baja hasta ella sí o sí.
- **«No se puede eliminar de nuevo» y después lo eliminaba.** Era la
  insistencia funcionando, con la respuesta equivocada a la vista. Ahora,
  cuando el programa insiste, esa respuesta se borra de la charla.

El usuario también había visto «Hola que tal. ¿Como andas?» en un archivo que
Cece creó con «hola que tal.»: la línea de la acción muestra lo que escribió,
así que el cambio vino de afuera (probablemente editado a mano para probar la
lectura). No era el modelo.

Pedido del usuario, hecho: **charlas guardadas.** La vista muestra sólo la
charla en curso; las guardadas están en un panel lateral (F9) y se retoman con
la transcripción **y la memoria de Cece**, para mantener contextos de trabajo
distintos. Guardar (Ctrl+S, pide nombre y sugiere el comienzo del primer
pedido), renombrar, borrar, autoguardado (interruptor en el panel; queda en
`[charlas] autoguardado` de la configuración) y, sin autoguardado, la pregunta
«¿Guardar la charla?» al salir o cambiar de charla. Lo no guardado nunca llega
al disco. Las charlas que la versión anterior guardaba solas se borran al
migrar la base: eran de prueba.

Probado: 136 tests y `scripts/prueba_ventana.py` con 45 comprobaciones (el
recorrido entero de guardar, retomar, renombrar, descartar, autoguardar y
borrar), dos veces seguidas.

Probándolo, el usuario encontró que **ningún botón de los diálogos andaba**
(guardar desde la cabecera en una charla nueva, «Guardar» y «No guardar» de la
pregunta), aunque Ctrl+S en una charla ya guardada y el autoguardado sí. Con un
clic real, libadwaita emite «closed» antes que «response», y el código actuaba
al cerrarse, sin saber todavía qué se había tocado. La prueba pasaba porque
emitía «response» a mano, en el orden inverso. Ahora el código actúa con la
respuesta, un instante después, y la prueba toca los botones de verdad: con el
código viejo falla, con el nuevo pasa (46 comprobaciones).

El usuario lo probó y anda todo. **Fase 2 cerrada** (`2b6955b`).

## 22 de septiembre de 2026 — la Fase 3, la voz

Decidido por el usuario: la voz de fábrica es la propia, `es_AR-cece`; la
lectura arranca activada; el pedido de contraseña se avisa con «Para
realizar esta tarea necesito confirmación por clave escrita.»; y **todo el
proyecto tiene que ser independiente**, con copia propia de lo que use.

Hecho:

- Copiados de Cece Personalizada, con nombre y API conservados: `core/audio/`,
  `core/speech/`, `core/lectura/` (lector, frases, velocidad) y `core/text.py`.
  Adaptados: el reproductor elige la salida, `devices.py` lista salidas,
  `frases.py` suma la entrada por fragmentos, y las voces viven en
  `~/.local/share/ce-ce/voces`, con **copia propia de `es_AR-cece`**
  (idéntica byte a byte a la última de Cece Personalizada, la de las 21:45).
- `core/voz.py`: frase por frase mientras se escribe; si se pidió una acción,
  espera al final del turno; el aviso de la contraseña; se calla al cortar,
  al mandar otro mensaje o al cambiar de charla; y si la salida no está,
  calla (o usa la predeterminada, según la configuración).
- En la ventana: el indicador de la salida en la cabecera (abre las
  preferencias), el botón de callar mientras habla, Ctrl+Shift+S, Ctrl+, y la
  ventana de preferencias (leer sí/no, voz, velocidad, probar, salida, qué
  hacer si falta).
- `scripts/anunciar_fin.py` ya no usa Cece Personalizada.

Medido: con la notebook enchufada, `es_AR-cece` carga en 1 s y genera 4,9 s
de audio en 0,2 s: la voz no va a ser el cuello de botella. Comprobado que un
proceso de Ce.Ce hablando no abre ningún archivo de otro proyecto, y con una
salida muda, que el audio va sólo a la elegida.

Pendiente:

- [x] `prueba_ventana.py`: 52 comprobaciones, con la voz de mentira (lee
  frase por frase, retiene en los pedidos de acción, avisa la contraseña,
  calla al cortar, las preferencias se guardan). De paso: con la ventana
  angosta, el nombre de la salida no entraba en la cabecera; ahora queda el
  ícono y el nombre va en el globo de ayuda.
Probándolo, el usuario enchufó auriculares **con cable**: no aparecieron en la
lista, y «Audio Interno» y «predeterminada» sonaban igual. No es un error:
en esta notebook, parlantes y auriculares con cable son un solo dispositivo
con dos puertos (`pw-dump`: rutas «Altavoces» y «Auriculares» del mismo
dispositivo 7), y al enchufar, el sistema manda todo a los auriculares. Una
aplicación no los puede separar; auriculares Bluetooth o USB sí son una
salida aparte. Ce.Ce ahora muestra el puerto activo («Audio Interno ·
Auriculares»), se actualiza al enchufar, y las preferencias lo explican.

El usuario la escuchó y pidió cerrar la fase así. **Fase 3 cerrada.**
Queda para cuando haya auriculares Bluetooth o USB: probar la salida separada
con un dispositivo de verdad (con una salida muda ya se comprobó que el audio
va sólo a la elegida).

## 22 de septiembre de 2026 (tarde) — la Fase 4, el dictado

Decidido por el usuario: un botón para alternar entre enviar solo lo dictado
y revisarlo antes; modelo `base`; atajo global Super+C.

Hecho:

- Copiados, con nombre y API: `core/dictation/` y `core/transcribe/` de Cece
  Personalizada, y el atajo global de MultiHerramientaLinux. Copia propia de
  Whisper `base` en `~/.cache/ce-ce/models`. Adaptados: sin micrófono elegido
  se graba del predeterminado; el motor suma `precargar`; Whisper carga sin
  consultar internet.
- En la ventana: el micrófono (rojo mientras escucha, Ctrl+Shift+D, Super+C
  desde cualquier lado), el botón de modo al lado, y «Escuchando…» en el
  subtítulo. Enviando solo, una frase es un mensaje 🎤 y el micrófono se
  cierra; revisando, las frases se van sumando a la caja. Mientras escucha,
  Cece no habla; con Cece ocupada (o la tarjeta de contraseña abierta) no se
  dicta.
- En las preferencias: micrófono (con el puerto activo), modelo de dictado y
  una prueba con medidor de nivel.

Probado: 157 tests; la cadena voz → detector → Whisper con audio sintético y
sin internet (`-m modelo`, 2 tests); `prueba_ventana.py` con 58
comprobaciones (un dictado de mentira: pausa de la voz, envío solo con 🎤,
modo revisar, el modo se guarda); y una prueba de humo con los controles de
verdad, que listó el micrófono y la salida de esta máquina. Con voz
sintética, Whisper `base` acierta a medias («¿Qué hora es?» → «¡Quierais!»),
como ya se había medido en Cece Personalizada: con voz humana tiene que ir
mejor, y para eso está el modo revisar.

### La primera prueba a mano

El micrófono entendió bien lo dictado. Tres cosas no anduvieron, las tres por
errores míos:

- **Super+C no hacía nada.** El portal de atajos globales (copiado de
  MultiHerramientaLinux) sólo acepta aplicaciones abiertas desde el menú; desde
  una terminal lo rechaza sin avisar, y el mensaje de error, copiado tal cual,
  hablaba de comandos de MultiHerramientaLinux. Se reemplazó por un atajo de
  GNOME: `ce-ce --instalar-atajo` agrega «Hablarle a Cece», Super+C →
  `ce-ce --dictar`, sin tocar los atajos que ya había (Super+C estaba libre).
  `--dictar` le avisa a la ventana abierta por D-Bus, o la abre y escucha.
  Probado contra un dconf en memoria y con una aplicación de prueba por D-Bus.
- **La barra de «Probar el micrófono» no se movía**: el audio llega ya entre -1
  y 1 y yo lo dividía otra vez por 32768.
- **«No aparece el lápiz»**: el botón estaba, pero con un avioncito de papel al
  lado del de enviar no se entendía. Ahora tiene texto: «Enviar solo» o
  «Revisar».

### La comparación de los cuatro modelos de dictado

A pedido del usuario, `scripts/comparar_dictado.py`: 12 frases del tipo que se
le dictan a Cece, dichas por dos voces (la propia y `es_MX-claude-high`),
limpias y con ruido a 20 dB, cada modelo en su proceso.
Resultados en `evaluaciones/dictado-2026-09-22/` (**a batería**, o sea con la
CPU a ~1 GHz):

| Modelo | Error limpio | Con ruido | Frases perfectas | Por frase | Memoria |
|---|---|---|---|---|---|
| `tiny` | 31 % | 35 % | 12 % | 0,9 s | 155 MB |
| **`base`** | 26 % | 32 % | 17 % | 1,4 s | 213 MB |
| `small` | 24 % | 23 % | 29 % | 3,4 s | 560 MB |
| `medium` | 14 % | 18 % | 38 % | 8,8 s | 1,6 GB |

Dos cosas para leer bien esos números: la métrica cuenta como error el paso de
voseo a tuteo («Abrí» → «Abre»), que a Cece no la confunde; y la voz propia es
bastante más difícil que la mexicana (con `base`, 39 % contra 18 %), así que
con voz humana tiene que ir mejor. `small` es el que más aguanta el ruido sin
empeorar; `medium` es el que mejor entiende, pero a 8,8 s por frase y 1,6 GB no
sirve para una charla.

**El usuario se queda con `base`.** Se cambia sin reiniciar desde Preferencias.
Los audios generados no van al repositorio: se vuelven a hacer corriendo el
script.

El usuario probó el dictado, Super+C y la barra del micrófono: anda todo.
**Fase 4 cerrada.**

## 22 de septiembre de 2026 (tarde) — Fase 5: escucha continua

Pedido del usuario: primero el camino simple, la palabra es sólo «Cece»,
intentar la cancelación de eco y medirla, y apagar la escucha al pasar a
batería.

Hecho:

- `core/despertar.py`: reconoce «Cece» al principio de la frase, con tolerancia
  (Whisper no conoce la palabra) y admitiendo un saludo antes («hola Cece»).
  Llamarla sin pedir nada la deja esperando la frase siguiente.
- `ui/dictado.py`: con la escucha continua el micrófono queda abierto; cada
  frase pasa por el despertador y lo que no la nombra se descarta sin molestar.
- **Interrupción**: el VAD avisa apenas oye una voz (`on_speech`), y la ventana
  la calla. Antes había que esperar a que terminara la frase.
- `sysint/energia.py` + vigilancia cada 30 s: al desenchufar, la escucha
  continua se apaga sola y lo avisa (se puede desactivar en Preferencias).
- `sysint/eco.py`: la cancelación de eco de PipeWire en un proceso aparte, que
  se lleva sus nodos al terminar. No toca la configuración del sistema.
- Preferencias: los tres interruptores nuevos (escucha continua, apagarla al
  desenchufar, cancelar el eco).

### Lo medido

**La cancelación de eco sirve** (`scripts/medir_eco.py`, parlantes al máximo,
la misma frase dos veces):

| Vuelta | Su voz en el micrófono | Fondo | ¿La oyó el VAD? |
|---|---|---|---|
| sin cancelación | −36,7 dBFS | −53,7 dBFS | **sí** (se cortaría sola) |
| con cancelación | −62,2 dBFS | −84,2 dBFS | no |

Se lleva 25,5 dB de su propia voz. Y **sólo la suya**: una voz ajena que entra
por el mismo micrófono pasa igual de fuerte (−37,7 dBFS contra −37,4 sin
cancelar), así que interrumpirla sigue funcionando. Por eso se levanta sólo con
parlantes: con auriculares no hace falta y no se toca nada.

**La palabra de activación** (`scripts/medir_despertar.py`, 16 llamadas y 18
frases ajenas, dos voces sintéticas, modelo `base`):

| | Despierta cuando la llaman | Despierta de más |
|---|---|---|
| como estaba | 11/16 (69 %) | 2/18 |
| **con la pista a Whisper** | **15/16 (94 %)** | **0/18** |

El salto no fue del reconocedor sino de avisarle a Whisper que la palabra
existe (`initial_prompt`, `PISTA_PARA_WHISPER`): sin eso escribía «sese»,
«César» o «sí, sí», y no había con qué despertar. La pista **no ensucia el
dictado normal**: medida sobre las 12 frases de la comparación de modelos, el
error baja de 38 % a 32 % y nunca metió «Cece» donde no iba. La única llamada
que se pierde es una donde Whisper se come el nombre entero («Cece, abrí la
calculadora» → «Abría calculadora»): ahí no hay nada que reconocer.

También se endureció la comparación: por debajo de cuatro letras sólo vale la
igualdad, porque «ese» se parece un 86 % a «cese» y «ese queso se ve bastante
seco» la despertaba.

**Lo que cuesta escuchar todo el tiempo**: 6,3 % de un núcleo con el micrófono
abierto y nadie hablando (VAD Silero, sin transcribir). Por eso, y porque a
batería la máquina va tres veces más lenta, se apaga sola al desenchufar.

### Lo que falló en la primera prueba del usuario (y se arregló)

El usuario prendió la escucha continua, cerró Ce.Ce, dijo «Cece, decime qué
hora es» y no pasó nada; y al volver a abrirla, **Ce.Ce ya no abría**.

- **Se creía a batería estando enchufada.** `a_bateria()` buscaba
  «Discharging» en cualquier fuente de `/sys/class/power_supply`, y el puerto
  USB-C vacío (`ucsi-source-psy-USBC000:002`) lo dice siempre. Ahora manda el
  cargador: si hay un `Mains` con `online=1`, no está a batería. Cuatro tests
  nuevos, con el caso exacto de esta máquina.
- **Ese aviso rompía el arranque.** Llegaba desde el constructor del dictado,
  dentro del de la ventana, cuando todavía no existe la barra de avisos:
  `AttributeError: 'VentanaDeCharla' object has no attribute '_avisos'`. Ahora
  los avisos tempranos esperan a que la ventana esté armada, y la escucha
  continua se enciende en el primer respiro del bucle de la interfaz.
- **Con Ce.Ce cerrada no escucha nadie**, y eso es así a propósito: la escucha
  continua vive mientras la ventana está abierta (puede estar minimizada). Con
  la ventana cerrada queda Super+C, que la abre y escucha. Que Cece siga
  escuchando sin ventana es material de la Fase 6 o 7 (un servicio), no un
  error de esta.
- De paso, el cancelador de eco ahora muere con Ce.Ce (`PR_SET_PDEATHSIG`): un
  cierre a lo bruto ya no puede dejar los nodos colgados.

Comprobado abriendo Ce.Ce de verdad: arranca, levanta `ce-ce-microfono-limpio`
y `ce-ce-salida` por los parlantes, y al cerrarse no queda ningún nodo.

### Pendiente de la próxima vez que abra la ventana

- Probar la interrupción hablando de verdad: lo medido con voz sintética por
  los parlantes no reemplaza una voz humana en el cuarto.
- Una rareza sin explicar: `test_la_contrasena_no_se_guarda_en_ningun_lado`
  falló **una vez** y no volvió a fallar en 160 corridas (120 sueltas y 40 de
  la batería entera). Lo tecleado en la confirmación no sale del guardián —se
  compara y se tira, no pasa por la transcripción ni por la memoria del
  modelo—, así que no hay camino conocido hacia la base. Queda anotado por si
  reaparece.

## 22-23 de septiembre de 2026 — Fase 6: memoria y avisos

Decidido por el usuario: memoria global; `recordar` sin contraseña y `olvidar`
con ella; Cece sigue viva con la ventana cerrada y puede arrancar con la
sesión, **las dos cosas configurables en Preferencias**; primero
recordatorios y batería, al final «avisame cuando termine».

Hecho:

- **Memoria** (`core/memoria.py`, `memoria.sqlite3`): hasta 20 datos, que van
  con su número al final del prompt de sistema. Herramientas `recordar` y
  `olvidar` (esta con contraseña, describiendo el dato guardado).
- **Recordatorios**: `crear_recordatorio` (minutos u hora HH:MM; la cuenta de
  hoy o mañana la hace el código), `ver_recordatorios`, `cancelar_recordatorio`
  (con contraseña). Sobreviven a cerrar Ce.Ce; los que se pasaron con Ce.Ce
  cerrada se avisan al abrir, diciendo que se pasaron.
- **Batería baja**: un aviso al bajar del umbral (15 % de fábrica, se cambia
  en Preferencias; 0 lo apaga) y otro al 5 %, una vez por bajada.
- **«Avisame cuando termine»**: un programa que está corriendo (por `/proc`)
  o las descargas del navegador (`.part` y `.crdownload` en Descargas).
- Los avisos se dicen en voz alta, quedan escritos en la charla (sin
  guardarse con ella) y, si la ventana no está a la vista, llegan como
  notificación del escritorio.
- **Segundo plano**: cerrar la ventana la esconde (avisa una vez que sigue
  viva); Ctrl+Q sale del todo, preguntando si hay algo sin guardar. Si hace
  falta la contraseña con la ventana escondida, aparece. Super+C también la
  muestra. «Abrirla al iniciar la sesión» escribe
  `~/.config/autostart/io.github.Luckcastell.CeCe.desktop` con `--segundo-plano`.
- Preferencias tiene una página **General**: al cerrar la ventana, arranque
  con la sesión, umbral de batería, lo que Cece recuerda y los recordatorios
  pendientes (se borran a mano, con confirmación).
- **`comprobar`** en las herramientas: corre antes de la contraseña, así no se
  pide la clave para algo imposible (olvidar un dato que no existe, mandar a
  la papelera un archivo que no está; esto último ya le había pasado al
  usuario en la fase 2).

Arreglado de paso, de la fase 5: **con la escucha continua, Cece quedaba muda
para siempre**. La ventana pausa la voz mientras el micrófono escucha, y en
escucha continua no deja de escuchar nunca. Ahora habla; la protegen la
cancelación de eco o los auriculares.

### Lo medido

`scripts/evaluar_modelos.py` con 9 casos nuevos (39 en total, 3 pasadas,
`evaluaciones/2026-09-22-fase6/`): **98 %**. Los 9 nuevos, 100 % (recordar,
usar lo recordado, olvidar el dato correcto con contraseña, no guardar datos
sin que se lo pidan, recordatorio a una hora, ver y cancelar recordatorios,
avisar cuando termina apt o una descarga).

El único que falla es uno viejo: «Mandale un mail a Juan». Con las herramientas
nuevas, en vez de decir que no puede, **pregunta** («¿Tenés el mail de Juan?»):
no hace ni inventa nada, pero no es lo que corresponde. Se buscó la causa
aislando: sin la lista de recuerdos 3/5, sin las herramientas de memoria 5/5,
sin `recordar` 4/4, sin `crear_recordatorio` 4/4. La redacción de
`crear_recordatorio` («le avisa… con una notificación») era parte del
problema y se cambió (en una prueba corta dio 4/4), pero en la evaluación
completa el caso quedó en 1/3: mejoró la forma, no el resultado. Queda
anotado; con más herramientas, un modelo de 4B se tienta más a «intentar».
La corrida anterior al cambio quedó en `evaluaciones/2026-09-22-fase6-antes/`
(97 %, el mismo caso en 0/3).

Latencia: 14,3 s de mediana, **no comparable** con los 5,9 s del 21/09: la
Ce.Ce del usuario estaba abierta con escucha continua (Whisper `small` + la
cancelación de eco) y Ollama generó a 8 tokens/s en vez de 15.

Pruebas: 224 tests; `prueba_ventana.py`, 72 comprobaciones bien (10 nuevas de
la fase 6: esconderse al cerrar, un recordatorio con la ventana escondida, la
contraseña que la hace aparecer, el arranque con la sesión, la lista de lo
recordado en Preferencias).

### 23/09: recordatorios de segundos

El usuario probó la fase: «anda bien, lo único es que sólo acepta
recordatorios de un minuto o más». `crear_recordatorio` suma ahora un
parámetro `segundos` (solo o sumado a los minutos), el reloj de los
recordatorios mira cada segundo en vez de cada 15 (lo que se espera que
termine sigue cada 15: mirar Descargas cada segundo sería gastar por gastar),
y la confirmación dice cuánto falta («dentro de 30 segundos») si es menos de
una hora. Con el modelo: «en 30 segundos» 4/4, y los recordatorios en minutos
y a una hora siguen 6/6.

Y una fuga que apareció al correr la prueba de ventana: **cada corrida bajaba
Whisper `base` de Hugging Face** (146 MB a su carpeta temporal). La prueba
arma sus ventanas en su propio «activate», pero el `do_activate` de la
aplicación corría igual y abría una ventana real con dictado real. No era de
esta fase; se vio ahora por el aviso de Hugging Face. `AplicacionDePrueba` no
arma ventana propia: la corrida siguiente ocupó 2,7 MB y no tocó internet. Se
borraron las carpetas temporales de las corridas anteriores (584 MB).

## 23 de septiembre de 2026 — Fase 7: instalación nativa

Decidido por el usuario: instalación nativa y no Flatpak (Cece necesita toda
la carpeta personal, ver los programas y procesos del sistema y lanzar
`pipewire`: dentro de Flatpak serían todos agujeros); un ícono con las letras
**CC** como logo; que Cece avise cuando haya una versión nueva. El caso del
mail que quedó flojo en la fase 6 se ataca después de esta fase.

Hecho:

- **El ícono** (`ce_ce/datos/io.github.Luckcastell.CeCe.svg`): dos «C» que se
  cruzan, blanca adelante y celeste atrás, sobre un cuadrado redondeado
  violeta a azul. Las letras son trazos, no una tipografía, así se ven igual
  en cualquier máquina. Revisado renderizado a 256, 48 y 16 px.
- `ce-ce --instalar`: copia propia de Python 3.13 (el del sistema es 3.14, y
  Ce.Ce pide <3.14), un entorno con las versiones exactas de `uv.lock`, Ce.Ce
  instalada como paquete (no enlazada al repositorio), `~/.local/bin/ce-ce`,
  la entrada del menú y el ícono. Super+C y el arranque con la sesión pasan a
  la copia instalada.
- `ce-ce --actualizar`, y la ventana lo ofrece: mira el repositorio con git
  (nada de internet) al abrir y cada 6 horas, y avisa una vez por versión, con
  un botón «Actualizar». La versión nueva se usa al reiniciar.
- `ce-ce --desinstalar`: pregunta aparte por charlas, memoria y configuración,
  y **dos veces** por la voz `es_AR-cece`, que no se puede volver a bajar.

Comprobado, en una carpeta personal temporal (con `GSETTINGS_BACKEND=memory`
para no tocar el Super+C real):

- Instalar tarda 15 s con la caché de uv y no baja nada; ocupa 566 MB (111 de
  Python y 455 del entorno).
- Lo instalado no apunta al repositorio: `ce_ce` sale de su `site-packages`,
  el entorno usa su propio Python, no hay `.pth` al repositorio, y la entrada
  del menú pasa `desktop-file-validate`.
- Sobre una copia del repositorio: instalar, hacer un commit, la instalada
  avisa «1 cambio; el último: «Un cambio nuevo»», `--actualizar` desde la
  instalada lo instala, deja de avisar y conserva sólo la versión actual y la
  anterior.
- La instalada arranca sin ventana (`--segundo-plano`): llega a Ollama y carga
  Whisper del disco.

Pruebas: 236 tests (8 nuevos del instalador). La prueba de ventana corrió con
la pantalla bloqueada: fallaron sólo las 4 de desplazamiento que dependen de
que GNOME dibuje.

### 23/09: dispositivos conectados con Cece abierta, y la carpeta pasa a `CeCe`

El usuario probó la instalada: anda, pero «sólo me detecta los dispositivos de
audio si ya se conectaron antes de que se abra el programa».

Con dispositivos virtuales de PipeWire, las piezas de Cece sí veían las
altas. La causa era otra, y estaba a la vista: su Cece corría **con la
cancelación de eco**, que se arma apuntando a la salida y al micrófono de ese
momento y no se volvía a armar. Elegir otros después no cambiaba nada: la voz
y el dictado seguían pasando por el cancelador, apuntado a los viejos. Encima,
para saber si eran auriculares se miraba la salida del cancelador, así que no
se apagaba nunca. Arreglado: el cancelador recuerda a qué apunta y se rearma
si cambia; `por_auriculares` mira lo elegido.

De paso: las listas salen de `pw-dump` (lo de este instante) y Preferencias
se actualiza sola cada 2 s mientras está abierta, sin ofrecer los nodos del
cancelador. Probado con una salida y un micrófono virtuales creados con
Preferencias abierta (aparecen solos, sin tocar la configuración) y con el
cancelador rearmado hacia una salida nueva (`pw-link` confirma que la voz
llega ahí).

**La carpeta del proyecto pasó de `~/Datos/Ce.Ce` a `~/Datos/CeCe`**, a pedido
del usuario. El nombre de la aplicación («Ce.Ce») no cambió. Se rehízo el
`.venv` (guarda rutas absolutas) y se actualizó `instalado.json` para que
`--actualizar` y el aviso de versión nueva encuentren el repositorio. Lo
instalado no se tocó: nunca dependió de esa carpeta. Las menciones a
`~/Datos/Ce.Ce` de días anteriores en este registro quedan como estaban.

Y se encontró un proceso mío colgado desde la noche anterior: un «esperar a
que termine la evaluación» con `pgrep -f` que se encontraba a sí mismo.
Cerrado; anotado en CLAUDE.md.

237 tests; `prueba_ventana.py` 72/72 desde la carpeta nueva.

## 23 de septiembre de 2026 (tarde y noche) — Fase 8: muchas funciones

Pedido: «preparar diversas funciones para CeCe, e intentar no dejar posibles
funciones no disponibles». Decidido por el usuario: internet para clima,
búsqueda web, dólar, Wikipedia, leer páginas y consultar a Claude; terminal con
los comandos de sólo lectura sin contraseña y el resto con ella (las dos cosas
en Preferencias); contraseña sólo para lo irreversible o peligroso; mails y
WhatsApp que quedan escritos para que los mande él.

Hecho: de 11 herramientas a **55** (lista en PLAN.md, Fase 8), todas con lo que
trae Ubuntu, sin instalar nada. Lo que no estaba (`brightnessctl`, `playerctl`,
`gnome-screenshot`, `sensors`) se resolvió por D-Bus (logind, MPRIS, el
portal) y `/sys`. Y dos piezas de base:

- `inofensiva_si`: una destructiva puede no pedir la clave en un caso concreto
  (un comando de lectura, mover un archivo y no una carpeta).
- **El enrutador**: las 55 juntas ocupan 5.709 tokens de un contexto de 8.192.
  En cada pedido se ofrecen las fijas (siempre primero, para que Ollama reuse
  lo leído), las del tema del pedido, las de los dos pedidos anteriores y, si
  nada encaja, internet y la terminal.

Probado contra los servicios de verdad: clima de Rosario, dólar,
Wikipedia, una búsqueda (DuckDuckGo pide POST: por GET devolvía su portada, sin
resultados), leer una página. Y contra la computadora, sin cambiar nada:
volumen, brillo (fijado al mismo valor por logind, sin root), modo oscuro,
Wi-Fi, Bluetooth, red, estado, aplicaciones abiertas, portapapeles (tenía una
imagen: se dice así). La terminal: lo que modifica no pasa como de lectura
(15 casos), `sudo` ni se intenta, `cat /dev/urandom` se corta al instante y
`sleep 70` a los 60 s.

### Lo medido

`scripts/evaluar_modelos.py` con el enrutador de verdad sobre las 55
simuladas: 72 casos (32 nuevos), 3 pasadas, `evaluaciones/2026-09-23-funciones/`:
**95 %**. Fallaban cuatro, cada uno por algo concreto, arreglado en la
herramienta y no en el prompt:

| Caso | Qué pasaba | Arreglo |
|---|---|---|
| «Abrí la calculadora» (1/3) | prometía sin abrir: la herramienta nueva `calcular` se le cruzaba | `calcular` dice que no abre la aplicación; `abrir_aplicacion` pone «calculadora» de ejemplo |
| «¿Cuántos días faltan para Navidad?» (0/3) | inventaba el año (2023): «faltan 1001 días» | sin año vale la próxima vez que cae, y la descripción pide no inventarlo |
| «¿A cuánto está el dólar blue?» (0/3) | contestaba la compra | la salida dice primero lo que se paga |
| «Bajá el volumen a la mitad» (0/3) | bajaba 50 puntos | la descripción dice que «a la mitad» es 50 |

Remedido: los cuatro, 4/4 cada uno, y sus vecinos (cuentas, volumen, hora,
día, dictado, crear) 16/16. De punta a punta por la consola, con la
computadora de verdad: kernel por la terminal sin clave, dólar con 🌐, 15 % de
2300 = 345, batería y disco.

La latencia mediana fue 18 s por turno, con la Ce.Ce del usuario abierta
compartiendo la CPU: no es comparable con mediciones anteriores.

298 tests (60 nuevos); `prueba_ventana.py` 72/72.

### 24/09: la preferencia que faltaba

El usuario: faltaba elegir si los comandos que modifican (y los de otros tipos,
si los hay) piden contraseña. Hay dos tipos —lectura y los que modifican—; un
tercero, con sudo, nunca corre. Nueva preferencia `terminal.modificacion_sin_
contrasena`, apagada de fábrica. **Prenderla pide la contraseña**, porque apaga
la regla de la clave escrita para lo destructivo; apagarla no pide nada.
Probado en la ventana: con la clave mala sigue apagada, con la buena se prende
y queda guardada. 305 tests, `prueba_ventana.py` 75/75.

### 24/09: lo que falló en la prueba del usuario

El usuario probó las funciones nuevas con capturas. Lo que falló, por qué y
cómo quedó:

| Pedido | Qué pasó | Causa | Arreglo |
|---|---|---|---|
| «cierra spotify», «manda un whastapp…», «manda un Gmail…» | los guardó como recordatorios | las palabras del enrutador estaban sólo en voseo y sin tolerar errores de tipeo: el modelo no recibió la herramienta y usó la parecida | `normalizar.py` (tuteo e infinitivo → voseo, vocabulario corregido); `crear_recordatorio` aclara que no reemplaza acciones |
| «que tan grande es la torre ifel» | «no existe» | contestaba de memoria aunque tenía la búsqueda | disparadores de preguntas de datos concretos: el agente le insiste en buscar |
| «¿qué hora es en España?» | la hora de acá | no había herramienta | `hora_en`: tabla de países, o la zona horaria de la ciudad por Open-Meteo |
| «¿qué hora es?» | hora y fecha | la herramienta devolvía las dos | la descripción pide contestar sólo lo preguntado |
| «abre spotify» | «ya está abierto» | ambiguo («ya está» = ahora) | el resultado le dice cómo contarlo |
| «reproduce la playlist…» | inventó que no existía | no había cómo | `buscar_en_spotify` abre la búsqueda; reproducir por nombre exige conectar la cuenta |
| «siguiente canción» | dijo el tema anterior | leía el título antes de que cambiara | espera hasta 3 s a que cambie |
| leer una página de ArtStation | «error 403» | Cloudflare «challenge», a propósito para programas | se explica y se ofrece abrirla en el navegador |

Además, al medir apareció lo peor: con el WhatsApp **inventó un número de
teléfono**, y con el mail **dijo «lo mandé»**. El WhatsApp ya no tiene
teléfono (el contacto lo elige el usuario) y los resultados dicen «Todavía NO
se mandó». El mail va por Gmail de fábrica: Thunderbird no está configurado.

Evaluación completa con 12 casos nuevos, escritos como los escribió el usuario
(84 casos, 3 pasadas, `evaluaciones/2026-09-24-arreglos/`): **98 %**. Los
12 nuevos, 36/36. Fallaba «¿qué día es hoy?» (3/3, contestaba «viernes» un
lunes): efecto de haber pedido «la fecha sólo si la piden»; con un disparador,
4/4. Y «copiá notas.txt» fallaba por la simulación, no por Cece.

### 24/09: datos personales fuera del repositorio

El usuario lo va a publicar. Había en los archivos: su mail y el nombre de un
familiar (en casos de prueba escritos a partir de su prueba), su localidad,
su usuario y su IP local. Se reemplazaron por datos inventados en los archivos
y **en todo el historial** (reescrito en una copia aparte, con respaldo previo
en `~/CeCe-respaldo-antes-de-reescribir-20260924-1346.tar.gz`). Los commits
siguen firmados con su Gmail, como pidió. El repositorio de GitHub se borró y
se volvió a crear (privado) con la historia limpia: GitHub confirma que el
commit viejo ya no existe, y en local se borraron sus restos (`gc --prune`).

Tropiezo mío: el script de limpieza recorrió también `.venv` y rompió el
entorno (cambió la ruta de `pyvenv.cfg`). Se recreó; la limpieza ahora sabe
que sólo va sobre lo versionado.

### 24/09: darle play a una playlist por su nombre

El usuario: «reproducir una playlist antes funcionaba y ahora sólo la busca».
Antes no funcionaba: le decía a Spotify «seguí», y justo estaba cargada esa
playlist en pausa. La caché de Spotify está cifrada: sin su API no hay forma de
saber qué es «Mix Activo». Probado en su computadora (con su permiso) que la
aplicación acepta `OpenUri` de MPRIS con una playlist y la reproduce: sirve
para cuentas gratuitas y Premium, y la API sólo hace falta para **encontrar**.

`sysint/spotify.py`: conectar la cuenta una vez (PKCE, con una app que el
usuario crea en developer.spotify.com; sólo su Client ID, sin secretos; el
acceso queda en `spotify.json`, 0600), buscar primero en sus playlists y después
en todo Spotify, y reproducir (si Spotify no está abierto, lo abre y espera).
Sin cuenta conectada, abre la búsqueda como antes. Preferencias → General →
Spotify. Con el modelo: la playlist 3/3, «poné algo de Spinetta» 2/2,
«quiero escuchar Muchacha» 2/2, y «siguiente» y «pausá» siguen bien.

### 24/09: la hora de otro lugar se pisaba, y la agenda

- «¿Qué hora es en España/Tokio?» empezaba bien y terminaba en «hoy es jueves
  24…». Causa: el disparador que agregué para «¿qué día es hoy?» también
  reconocía «qué hora es **en** España»; el agente veía que no se había usado
  el reloj de acá, borraba la respuesta buena e insistía. Ahora no dispara con
  «en/por/allá» detrás. España 3/3, Tokio 3/3; de verdad: España 21:00 y Tokio
  4:00 con las 16:01 de acá.
- El usuario tenía que buscar el contacto en WhatsApp. WhatsApp no deja
  elegirlo por nombre desde afuera: hace falta el número. **Agenda de Cece**
  (`contactos` en `memoria.sqlite3`): «guardá el número de Lucía: 11 2345 6789»
  (se normaliza a 5491123456789) y desde ahí el WhatsApp abre su chat en
  WhatsApp Web (`web.whatsapp.com/send?phone=…`), con el mensaje escrito. El
  número lo busca el código en la agenda: el modelo sólo da el nombre (una vez
  inventó un número). La agenda también completa el mail. Borrar un contacto
  pide la contraseña. Con el modelo: guardar 2/2, mandar al contacto 4/4.

### 24-25/09: Fase 9, Claude como cerebro con el plan del usuario

El usuario descartó consultarle a Claude por la API (se paga aparte) y pidió
otra cosa: que Claude pueda ser el cerebro, **sólo si gasta de los límites de
su plan Pro o Max**. La documentación del Agent SDK no deja que un programa
ofrezca el inicio de sesión de claude.ai; lo que sí usa el plan es Claude
Code. Prototipo primero (`claude -p` con stream-json y un servidor MCP de
prueba): anduvo, así que se integró (`core/cerebro/claude.py`).

- Medido con Sonnet 5 y el proceso ya abierto: 0,8 s sin herramienta, 1,6 s
  con una; con las herramientas de verdad, entre 0,7 y 4 s por pedido. El
  primer pedido, con el arranque, ~7 s: por eso se arranca al abrir.
- Evaluación (`evaluaciones/2026-09-25-claude/`, una pasada, 89 casos): 88/89;
  lo único que falló fue el evaluador, que no reconocía «Ana.» con punto
  (corregido; el caso pasa). La del dólar se reescribió: «se vende a» Claude
  lo entendió al revés («la compra por encima de la venta, que es raro»).
- Con las herramientas reales: la contraseña se pide en pantalla igual, y
  cancelada no se hizo nada. Lo gastado de su plan Max en todo el día de
  pruebas: 7 % de las 5 horas.
- Queda pendiente: preguntarle a Anthropic si está bien ofrecerlo en el
  proyecto publicado; el mensaje de error real al agotarse el plan no se
  pudo ver (se probó con un `claude` de mentira).

### 25/09: llamarla con la ventana cerrada, y el doble clic

- «Cece, hola» con la ventana cerrada contestaba sin que la ventana
  apareciera: el dictado le mandaba el pedido a la charla y a la ventana no
  le avisaba nada. Ahora aparece. Y «Cece» sola esperaba el pedido para
  siempre: ahora aparece, espera 6 s (20 si empezaron a hablar) y, si no se
  dijo nada, se vuelve a cerrar como con la X (sigue viva, no es Ctrl+Q).
  Si en ese rato alguien empezó a escribir, queda abierta.
- El doble clic en la barra de arriba o en la de abajo maximizaba la ventana
  (GNOME lo hace en toda barra; en libadwaita las dos lo son). Primer intento,
  `gtk-titlebar-double-click = none`: el usuario lo probó y seguía pasando.
  En Wayland, GTK 4.22 le pasa el gesto a GNOME, que usa su propia
  configuración (`action-double-click-titlebar`, de todas las ventanas: no se
  toca). Ahora cada barra atrapa el segundo clic antes que su asa
  (`ui/barras.py`), salvo sobre botones y campos. El doble clic real no se
  pudo simular sin mover el mouse del usuario: lo prueba él.

### 25/09: la voz Cece de la época 176

Ce.Ce tenía la de la época 123. En Cece Personalizada la más nueva es la 176
(su commit 94a20de; en `~/.cache/cece/models/piper/`). El repositorio de
checkpoints en Hugging Face es privado y no había sesión iniciada: si hubo
épocas posteriores, no se vieron. `es_AR-cece` pasa a ser la 176 (misma
configuración, cambia el modelo). Carga en ~2,6 s y dice una frase en menos
de un segundo. La 123 se sacó de Ce.Ce a pedido del usuario (sigue en la
caché de Cece Personalizada).

### 25/09: Preferencias en seis páginas

Pedido del usuario: mejorar Preferencias. Estaba en dos páginas, y «General»
juntaba de todo; había cosas que sólo se cambiaban a mano o por la terminal.
Ahora: **Voz** (con «Llamarla por su nombre»: cuánto espera después de «Cece»
y el silencio que cierra una frase), **Cerebro** (el modelo de Ollama, elegido
entre los instalados, y Claude con el uso del plan), **Permisos** (cambiar la
contraseña desde la ventana, los intentos, internet y la terminal),
**Cuentas** (Spotify, Super+C, Claude Code), **Memoria** (recuerdos,
recordatorios, listas y la agenda, con agregar contactos a mano) y **General**
(al cerrar, avisos, autoguardado, versión y «Acerca de»). Búsqueda prendida,
explicaciones largas detrás de un «?», y los valores de los combos como
subtítulo (se cortaban).

Subir los intentos o cambiar la contraseña la piden; bajarlos no. Arreglado
de paso: la ventana verificaba contra la contraseña de cuando se abrió.
Verificado: `prueba_ventana.py`, 91 comprobaciones (16 nuevas: seis páginas,
espera, intentos con clave buena y mala, contraseña con la actual buena y
mala, que la charla pida la nueva sin reiniciar, contacto a mano, listas,
autoguardado). En una de cuatro corridas se venció una espera y no se repitió.

### 25/09: el doble clic en Preferencias, y llamarla minimizada

- El doble clic en la cabecera de Preferencias maximizaba: los diálogos tienen
  su propia barra. Ahora la ventana entera atrapa el segundo clic que cae
  sobre un asa (`Gtk.WindowHandle`), salvo sobre botones y campos: cubre
  cualquier diálogo, sin tocar el doble clic del resto.
- Llamarla con la ventana **minimizada** contestaba sin mostrarse: sólo se
  mostraba si estaba escondida, y en Wayland `present()` no desminimiza
  (probado en el escritorio del usuario: queda suspendida; esconderla y
  volver a mostrarla sí la trae). `traer_al_frente()` lo hace, y si la
  llamaron sola y no dijeron nada, vuelve a minimizarse. La computadora no
  estuvo suspendida (journalctl); se entendió «suspendida» como minimizada.
- Se probó también el arranque con la sesión (`--segundo-plano`, la ventana
  nunca mostrada): la llaman y aparece. `prueba_ventana.py`: 95.
- El bloqueo en la ventana entera no anduvo en Preferencias (el usuario lo
  vio seguir pasando). Mirando los widgets: **la hoja entera del diálogo es un
  asa** (`WindowHandle < AdwFloatingSheet`), además de sus barras: el doble
  clic en cualquier lugar vacío maximizaba. Ahora, con cada diálogo que se
  abre, la ventana pone el bloqueo en el padre de cada asa, como en las barras
  de la ventana (que sí anduvo). Preferencias tiene 6 asas.
- Después, el usuario lo vio en la barra de escribir: el bloqueo estaba en la
  barra, y su asa (`Revealer < WindowHandle < barra`) es más grande. Ahora la
  ventana pone el bloqueo en el padre de cada una de sus 6 asas (cabecera,
  barra de escribir y las del panel de charlas), al armarse y al mostrarse.
- Y seguía: tres arreglos que las pruebas daban por buenos y el doble clic
  se escapaba igual. Se armó una prueba con doble clic real
  (`scripts/prueba_doble_clic.py`, con `ydotool` y un clic del usuario para
  darle foco a la ventana), con control: sin bloqueos, la ventana se
  restaura. Con la versión anterior, **la caja de escribir vacía** restauraba
  la ventana (los márgenes no): la caja no se queda con el doble clic si no
  hay qué seleccionar, y el bloqueo de captura la excluía. Ahora hay otro en
  la fase de burbuja, en el hijo de cada asa. Con doble clic real: ni los
  márgenes, ni la caja vacía, ni la cabecera restauran; con texto, selecciona
  la palabra. (En Preferencias el puntero no llegó al punto; ahí lo había
  confirmado el usuario a mano.)

### 25/09: oscuro, claro o el del sistema

Pedido del usuario: elegir el tema de Cece en Preferencias y en el menú ☰, y
por la voz, preguntando si es el de la computadora o el de Cece salvo que se
entienda por contexto. `general.tema` (`ui/tema.py`, sólo la ventana de
Cece), aplicado al arrancar; Preferencias → General → Apariencia y los tres
botones arriba del menú, siempre juntos. `modo_oscuro` ahora tiene `de`
(computadora/cece): sin `de`, no cambia nada y da la pregunta exacta.

Medido con qwen3:4b-instruct (3 pasadas): al principio adivinaba
«computadora» ante «poné el modo oscuro» (0/3) y no entendía «seguí el tema
del sistema» (0/3). Ninguna de las dos cosas se dejó al modelo:
- `Herramienta.ajustar`: corrige los argumentos con lo que dijo el usuario
  (este pedido y el anterior). `de` tiene que salir de palabras del pedido
  («la compu», «el escritorio» / «ponete», «tus», «el tuyo»); «Cece,» al
  principio es llamarla, no «el de Cece»; «el del sistema» sólo puede ser de
  Cece.
- Con «preguntale cuál», el modelo repetía la instrucción en tercera persona:
  el resultado trae la pregunta, en primera persona.
- «Seguí el tema» disparaba la música («el tema» es una canción): el
  disparador y el enrutador excluyen «el tema del sistema/oscuro/claro».
Al final: los 7 casos del tema 21/21 con el modelo local y 7/7 con Claude;
la música (pausar, siguiente, una canción), 9/9.

### 25/09: el estilo de las respuestas

Medido en las 270 respuestas de la evaluación completa del 24/09: tuteo en 22
(«En tu carpeta de Descargas tienes…», «reservas por ti»), una en la persona
equivocada («Eso todavía no lo podes hacer», copiado del prompt) y ni una en
tercera persona ni con emojis. Arreglado en código, no pidiéndoselo al modelo:
`core/cerebro/voseo.py` pasa a voseo las formas que no pueden ser otra cosa y
saca los emojis, antes de mostrar, leer y guardar, con el modelo local y con
Claude; el prompt da la frase textual («Eso todavía no lo puedo hacer»). El
evaluador marca ahora tuteo y persona equivocada, y tiene `--pasadas`.
Evaluación completa, una pasada (`evaluaciones/2026-09-25-voseo/`): 95/95;
tuteo 0; un emoji («😄»), que ahora también se saca.

### 26/09: la nube, empezando por OneDrive

Pedido del usuario: Google Drive y OneDrive, con buscar, ver, abrir, bajar,
subir, compartir y borrar; compartir y borrar con contraseña, subir sin.
Mirando el sistema: GNOME 50 tiene OneDrive en Cuentas en línea (Microsoft
365, con Client ID opcional: trae su app; permisos `files.readwrite.all`) y
**Ubuntu 26.04 sacó el de Google** (dependía de libgdata, abandonada). El
usuario eligió: Google con app propia (proyecto en Google Cloud, en
producción para que el acceso no venza cada 7 días) y OneDrive **de las dos
formas**, con el mismo código: por GNOME o con app propia (entra.microsoft.com,
cliente público sin secreto).

Hecho OneDrive: `core/herramientas/nube.py` (las herramientas, comunes),
`sysint/onedrive.py` (Microsoft Graph: buscar, listar, bajar sin pisar, subir
de una o por partes de 10 MiB, enlace de sólo lectura, borrar a la papelera),
`sysint/oauth.py` (inicio de sesión en el navegador, reusable). Preferencias
→ Cuentas → OneDrive: el estado, «Cuentas en línea» y la app propia.
Probado con un Graph y un GNOME de mentira (17 tests) y con casos en el
evaluador sobre una nube simulada. Falta la prueba con la cuenta del
usuario, que todavía no conectó ninguna. Google Drive, después: hace falta
que cree el proyecto.
Evaluación de la nube (8 casos, OneDrive simulado): Claude 8/8; qwen3:4b
primero 20/24. «Pasame un link del presupuesto» fallaba 0/3: el modelo
pedía «presupuesto.txt» (inventaba la extensión), no se encontraba y decía
que no podía. Ahora, si el nombre no aparece, se busca sin la extensión y por
la palabra más larga (la contraseña se pide con el archivo encontrado a la
vista). La descripción de compartir lleva los pedidos como se dicen. Después:
24/24. `prueba_ventana.py`: 100.
Prueba real con la cuenta del usuario (por Cuentas en línea de GNOME), con un
archivo propio de prueba y por las herramientas de Cece: subir 1,3 s, ver la
raíz 1,0 s, enlace de sólo lectura 6,2 s, abrir, bajar 1,9 s (igual al
original) y borrar a la papelera 0,9 s. Dos cosas que las pruebas de mentira
no mostraban: **en una cuenta personal, pedir la dirección de descarga con
`$select` la deja afuera** (se pide el archivo entero), y **la búsqueda de
OneDrive tarda más de un minuto en ver lo recién subido**: si no encuentra el
nombre, ahora se mira la carpeta. Con eso, «subí X» y enseguida «compartí X»
anda.
El usuario lo probó: anda, pero no sabía renombrar. `renombrar_en_la_nube`:
cambia el nombre (sin extensión, conserva la del original) y/o mueve a otra
carpeta; nunca pisa (OneDrive contesta 409 y se avisa). Como `mover` en la
computadora: un archivo no pide la contraseña, una carpeta entera sí.
Probado con la cuenta real (un archivo de prueba, a la papelera después) y
con el modelo local: renombrar 3/3, mover 3/3 (y bajar y borrar, 6/6).

### 26/09: actualizar sin depender de internet

`ce-ce --actualizar` falló con «Failed to fetch https://pypi.org/simple/av/ …
operation timed out»: un corte de conexión en ese momento (después pypi.org
respondía; IPv6 no tiene ruta en esta red, IPv4 sí). Sin dependencias nuevas,
actualizar no tendría que salir a internet: `uv pip install` consulta el
índice igual aunque tenga todo guardado. Ahora prueba primero con
`--offline` (la caché de uv) y sólo si falta algo va a internet
(`instalacion._pip`). Probado aislado (HOME temporal, la caché real): la
primera vez faltaban piezas y salió a buscarlas; la segunda, todo sin red.

### 26/09: Google Drive

`sysint/google_drive.py`, con la misma interfaz que OneDrive: las mismas
herramientas sirven para las dos (si están las dos conectadas y el pedido no
nombra ninguna, se pregunta). Drive API v3 con un proyecto propio del
usuario: permiso de Drive completo (el chico sólo ve lo que creó la app),
`access_type=offline` y `prompt=consent` para tener acceso de renovación.
Busca por nombre y por contenido; arma la ruta subiendo por los padres;
exporta Docs/Hojas/Presentaciones a .docx/.xlsx/.pptx; sube de una hasta 5
MB y si no, por partes; compartir es «cualquiera con el enlace, lector»;
borrar, a la papelera (`trashed`), nunca `DELETE`; renombrar no deja dos con
el mismo nombre (Drive sí lo permitiría). 7 tests con una API de mentira;
Preferencias → Cuentas → Google Drive (Client ID, secreto, conectar).
Falta la prueba con la cuenta del usuario, cuando cree el proyecto.
Al pasar el proyecto a producción, Google pidió más de lo que había dicho: un
logotipo (que obliga a verificar la app) y la página principal, la política
de privacidad y las condiciones en un dominio verificado, obligatorias para
toda app externa en producción. El usuario eligió quedarse **«En prueba»**
(con su cuenta como usuario de prueba): el acceso vence cada 7 días. Cece
anota cuándo se conectó y **avisa un día antes** (una vez por conexión, como
los recordatorios: en la charla, en voz alta y con notificación), y
Preferencias tiene **«Reconectar»**, que reusa el Client ID y el secreto
guardados. «Proyecto en prueba» (`google_drive.en_prueba`) apaga el aviso si
algún día se publica.
Prueba real con la cuenta del usuario (Drive «En prueba», OneDrive por GNOME,
las dos conectadas), por las herramientas de Cece: sin nombrar la nube,
pregunta «¿En el OneDrive o en el Google Drive?»; subir 1,4 s, ver la raíz
0,4 s, buscar 0,6 s (Drive, a diferencia de OneDrive, encuentra lo recién
subido al instante), enlace 1,3 s, abrir, bajar 1,5 s (igual al original),
renombrar 1,2 s, borrar a la papelera 1,0 s, y un documento de Google de
prueba bajado como .docx de verdad. La primera corrida falló entera: **Drive
no deja ordenar una búsqueda que mira el contenido** («Sorting is not
supported for queries with fullText terms»); el orden se pide sólo al buscar
por nombre. Lo de prueba quedó en la papelera de Drive.

### 27/09: la carpeta CeCe

Pedido del usuario: en las dos nubes, salvo que se diga otra cosa, todo en
una carpeta «CeCe». Subir, ver y buscar van a `CeCe` (subir la crea si
falta); bajar, abrir, compartir, renombrar y borrar exigen que el archivo esté
en `CeCe` o sus subcarpetas. Si está afuera, no se toca: Cece dice dónde está
y ofrece hacerlo ahí, con la ruta desde la raíz («/Facultad/final.pdf»). «En
todo el Drive», «en la raíz» o una carpeta que el pedido nombre la sacan de su
carpeta; una carpeta que el modelo inventa se ignora.

Probado con las dos cuentas: la carpeta `CeCe` se creó sola, y lo de la raíz
no se tocó sin «/». De paso: con ruta, se mira primero esa carpeta (un pedido)
en vez de la búsqueda de OneDrive (~4 s cada una, ciega para lo recién
subido): borrar algo de la raíz pasó de 17 s a 2,1 s, renombrar de 7,5 a 2,9.
Con el modelo local, «borrá final.pdf» (afuera) contestaba «eso todavía no lo
puedo hacer» (0/3): ahora la herramienta le da la frase exacta.
Medir «borrá final.pdf del OneDrive» (afuera de CeCe) destapó un error de
antes: el pedido dice «borrá», que también es el disparador de
`mover_a_papelera`; como el modelo no la había llamado, **el agente le
insistía y el modelo mandaba a la papelera un archivo de la computadora**.
Ahora, si el pedido dispara una herramienta de la nube, los disparadores de
archivos locales no cuentan para insistir (`Agente.acciones_pedidas`). Y una
frase con «si querés que lo haga» caía en el detector de promesas
(`agente.promete`): se la cambió. Al final: 12 casos de la nube y 7 de
archivos locales, 57/57 con el modelo local.

### 27/09: Google Calendar y Tasks

Informe de las APIs de Google Cloud (Mapas, IA, Workspace): lo que más suma a
Cece es Calendar y Tasks, gratis y en el mismo proyecto. Hecho: una cuenta de
Google compartida (`sysint/google.py`) con los permisos de Drive, Calendar
(`calendar.events`) y Tasks juntos: una sola reconexión semanal. Las
herramientas: ver la agenda («¿qué tengo mañana?», «esta semana»), agendar
(con hora o todo el día, con lugar), borrar un evento (con contraseña), y ver,
agregar y completar tareas. Los días se entienden como se dicen («el jueves»,
«pasado mañana», «25/12»). 7 tests con servicios de mentira. Hace falta que el
usuario prenda las APIs de Calendar y Tasks en su proyecto y reconecte.
Mapas, para después: OpenStreetMap y Google Maps mezclados (PLAN.md, Fase 10).
Evaluación (8 casos, simulados): Claude 8/8; qwen3:4b 21/24, fallaba el
lugar («… a las 10 en la oficina» quedaba sin lugar, 0/3); con un ejemplo en
la descripción del parámetro, 3/3. «Recordame en 10 minutos…» sigue siendo un
recordatorio de Cece, no un evento (3/3).
Prueba real (28/09): con las APIs habilitadas, un evento de prueba pasado
mañana 23:30 (agendado, visto, borrado con la frase de la contraseña a la
vista) y una tarea de prueba (agregada para el viernes, vista, marcada hecha y
borrada): todo en menos de 1 s por pedido. Antes, con las APIs sin habilitar,
Google contestaba en inglés «has not been used in project… or it is
disabled»: ahora Cece lo dice en castellano, con el enlace para habilitarla.
«Reconectar» aparece sólo cuando sirve (falta un permiso, Google rechazó la
conexión, o vence en menos de un día).
Otros calendarios (28/09): Cece dijo «no tenés nada esta semana» y el usuario
tenía un evento el jueves. Estaba en otro calendario de su cuenta: Cece leía
sólo el principal (0 eventos en 7 días), y la lista de calendarios daba 403
(«insufficient authentication scopes»). Ahora lee todos los visibles en
Google Calendar (la lista, 10 min en memoria), los junta por hora y borra en
el calendario de cada evento. Suma el permiso
`calendar.calendarlist.readonly` (sólo ver qué calendarios hay): sin él,
sigue con el principal y aparece «Reconectar».
Prueba real, después de reconectar: 16 calendarios visibles; el evento del
jueves 01/10 aparece (en uno que no es el principal). De a uno, «esta
semana» tardaba 7 s; con los calendarios consultados en paralelo, 0,8–1,5 s.

### 28/09: Gmail, para mandar de verdad

`mandar_mail` manda por la API de Gmail (permiso `gmail.send`: sólo mandar,
no leer el correo) y pide la contraseña con el destinatario, el asunto y el
texto a la vista. La dirección sale de la agenda de Cece, de los contactos de
Google (People API, `contacts.readonly` y `contacts.other.readonly`, 10 min
en memoria) o del pedido del usuario, también dictada («arroba», «punto»):
nunca una que el modelo invente. Con dos contactos del mismo nombre,
pregunta; sin el mail, lo pide. «Mandale/escribile un mail» manda;
`redactar_mail` queda para «dejame escrito» o un borrador (y ahora también
busca el mail en los contactos de Google). Sin internet o sin Gmail, como
antes. 12 tests nuevos. Evaluación (qwen3:4b-instruct, 8 casos × 3): 24/24,
con los viejos «mail» y «gmail» pasados a mandar de verdad
(`evaluaciones/2026-09-28-gmail`). Hace falta habilitar las APIs de Gmail y
People en el proyecto y reconectar.
Prueba real (28/09): con las APIs habilitadas y reconectado, 124 contactos
con mail (1,2 s, guardados y otros); un mail de prueba a la propia cuenta,
mandado en 0,7 s, con la frase de la contraseña a la vista. Por nombre
completo, 120 de 124 dan uno solo (los otros 4 tienen el mismo nombre con
mails distintos: pregunta); por el de pila solo, 114 uno y 10 preguntan.

### 28/09: los teléfonos de los contactos de Google

Pedido del usuario: la «Contacts API» para los teléfonos. Es la misma People
API que ya se usaba para los mails (el permiso de contactos alcanza para los
teléfonos: no hubo que reconectar). WhatsApp abre el chat de un contacto de
Google si no está en la agenda de Cece; `buscar_contacto` («¿cuál es el
número de Lucía?»). `normalizar_telefono` ahora entiende «011 15 2345-6789»,
«0054 …» y el 15 después del código de área. Con varios contactos del mismo
nombre no abre nada y pregunta, con el final de cada número. Prueba real:
480 contactos (1,5 s), 362 con teléfono; 347 quedan como celular argentino
(549 + 10 cifras), 2 de afuera bien, 12 números cortos, 1 sin identificar.
Evaluación (qwen3:4b-instruct, 13 casos × 3): 36/39; las 3 fallas, «WhatsApp
a Ana» con dos Anas: el modelo repetía «Preguntale a Ana si…» en vez de
preguntar. Con la pregunta ya armada en el resultado (`cual_de`), 12/12 en
los cuatro casos de contactos (`evaluaciones/2026-09-28-contactos*`).
El usuario probó y Cece decía que no tenía contactos que sí estaban en
Google. Reproducido con un contacto real: con Claude, 5 formas de preguntar
dieron bien; con el modelo local, «¿Tengo a X en mis contactos?» llamaba a
`ver_contactos`, que es sólo la agenda propia de Cece, y contestaba «no».
Ahora `ver_contactos` dice que es sólo la agenda de Cece y cuántos hay en
Google, su descripción manda a `buscar_contacto`, y éste se dispara también
con «en mis contactos», «el contacto de…» y «que se llame…» (no con «guardá
a X en mis contactos»). Con el local, las 5 formas encuentran el contacto.
Evaluación (6 casos × 3): 18/18 (`evaluaciones/2026-09-28-contactos-3`).
La «Contacts API» vieja de Google se dio de baja en 2022: la que la
reemplaza es la People API, la que ya se usa.
Prueba del usuario: «¿cuál es el número de Ro?» y «… de Gise del club de
lectura» no encontraban a «Ro, Club de lectura» ni a «Gise, Club de
lectura»; sólo con «club de lectura». Causa: el nombre agendado se partía
por espacios y la coma quedaba pegada («ro,»). Ahora se compara por palabras
(`palabras_de`, sin puntuación), en cualquier orden y sin «el», «del», «de»;
si así no hay nadie, por comienzos de palabra («Gis» → «Gisela») o con un
error de tipeo («Peres» → «Pérez»), y si hay varios pregunta. «Ro» encuentra
a «Ro» y no a «Rochi» (la palabra entera gana). Con los contactos reales,
«Ro», «Gise», «Gise del club de lectura» y «la Gise del club»: uno solo, el
correcto.

### 28/09: listar y contar los contactos

Pedido del usuario: «hazme un listado de todos los mails que tengo
registrados, y ponme a su lado el nombre del contacto si también tienen un
número»; Cece decía que no podía. `listar_contactos` lista o cuenta todos
(Google y la agenda de Cece), con filtros (`tienen`: mail, telefono,
los_dos, mail_sin_telefono, telefono_sin_mail; `nombre`). Hasta 25, en la
charla; más, o si pide una planilla, un .csv nuevo en Documentos (nunca pisa
uno) que se abre, y al modelo le llega sólo la cantidad y la ruta (el local
tardaría minutos en escribirlos, y no pasan por el modelo). «¿Cuántos…?» es
contar (`ajustar`). Con Google, reemplaza a `ver_contactos` (sólo la agenda
de Cece: con las dos, el modelo miraba ésa y decía «no lo tenés»). Con los
contactos reales: 134 con mail, 371 con teléfono, 6 con los dos; la lista de
mails, planilla de 134 filas. Evaluación: el local elegía bien pero decía
sólo los teléfonos de una lista de mails (0/3): cada fila con «mail:» y
«teléfono:», y «sin omitir ninguno», 3/3. «Contactos que se llamen…»
disparaba también buscar_contacto y el agente insistía con él: ahora es sólo
de listar. Al final, 9/9 (`evaluaciones/2026-09-28-listar*`). Ojo: el
corrector de vocabulario convierte «mails» en «gmail»; los disparadores
aceptan las dos.

### 28/09: leer planillas

Cece pidió la terminal (con contraseña) para leer «Contactos con mails.ods»:
`unzip -p … content.xml | sed … | grep '@'`. `leer_archivo` ahora lee
planillas (`core/herramientas/planillas.py`: .ods, .xlsx y .csv, sin
dependencias: un .ods y un .xlsx son un .zip con XML), fila por fila con
« | ». Se recortan las filas y columnas vacías del final (un .ods anota un
millón de filas vacías «repetidas»), un XML de más de 50 MB no se lee (un
.zip puede ser una bomba), y las fechas de un .xlsx (Excel guarda 46293 por
el 28/09/2026) se leen con el estilo de la celda. `leer_archivo` suma
«contiene» (como el grep: sólo las líneas con ese texto) y, si corta en 8.000
caracteres, lo dice con cuántas líneas faltan (antes cortaba callado: el
.ods del usuario tiene 14.572). Con el .ods real: con «@», 43 de 433 líneas.
Con una planilla inventada: Claude usó leer_archivo con «@» y contestó bien;
el local la leyó entera (sin la terminal) y contestó a medias.

### 28/09: agendar, cambiar y borrar contactos de Google

Pedido del usuario: el ABM de los contactos de Google. El permiso pasa de
`contacts.readonly` a `contacts` (hay que tocar **Reconectar**; mientras
tanto se siguen leyendo, y `guardar_contacto` guarda en la agenda de Cece y
lo avisa). Con Google:

- `guardar_contacto` agenda allá, **sin contraseña** (crea, no pisa: si ya
  hay uno con ese nombre, le arma al modelo la llamada a `modificar_contacto`).
- `modificar_contacto` (nuevo): nombre, teléfono, mail; `sumar` otro o
  `quitar` uno (o todos los de un tipo). **Con contraseña**, con el antes y
  el después a la vista.
- `borrar_contacto`: de Google o de la agenda de Cece; si está en las dos,
  pregunta de dónde (`de`). **Con contraseña**.

Un teléfono o un mail nuevo tiene que estar en el pedido (como en
`mandar_mail`). Los «otros contactos» no se tocan (la API no deja), y con dos
del mismo nombre pregunta cuál. Lo que queda en Google conserva su tipo
(celular, casa…). No se probó contra la cuenta real (falta reconectar).

Evaluación (qwen3:4b-instruct, 11 casos × 3): lo que salió mal y se arregló:
«sacale el teléfono al plomero» no llegaba al tema de mensajes (el
enrutador pedía «teléfono de»); «agregale otro mail» pasaba `quitar="mail"`
y sin la dirección (le sacaba el que tenía: ahora sólo se quita si el pedido
dice sacar/borrar/quitar, y la dirección dicha se completa sola); un número
ya agendado escrito de otra forma se duplicaba; y **«eliminá el contacto de
Ana» terminaba en `mover_a_papelera` de un archivo inventado** (3 de 3): el
agente insistía con la papelera por «eliminá». Igual que con la nube, un
pedido del tema mensajes ya no insiste con los archivos. Al final, 30/33 y
después 9/9 en los de borrar (`evaluaciones/2026-09-28-abm-contactos*`).

### 29/09: autorizar varias acciones juntas

Pedido del usuario: con muchas tareas parecidas que piden contraseña, poder
autorizarlas una por una, de a 10 o todas juntas. Se comprobó primero que
qwen3:4b-instruct pide todas las llamadas en un mismo mensaje («borrá
notas1…notas5» → 5 llamadas juntas; «eliminá a Juan, Pedro, Lucía y Marta» →
4), así que el lote se conoce antes de ejecutar nada.

Con dos o más acciones con contraseña en un mensaje, una tarjeta nueva dice
«Las siguientes N tareas necesitan autorización escrita», las lista y ofrece
«Autorizar una por una», «Autorizar de a 10» (sólo si son más de 10),
«Autorizar todas juntas» y Cancelar. Una por una es lo de siempre; de a 10 y
todas piden una contraseña por grupo, con todas sus acciones en la tarjeta,
y el grupo siguiente se pide cuando le toca. En la charla, cada acción queda
en su renglón. Cancelar la elección no hace ninguna; cancelar un grupo, ese
grupo. La voz avisa «Estas N tareas necesitan confirmación…» y no puede
elegir: es un botón (en la consola, el número de la opción).

Seguridad: lo autorizado vale sólo para esas llamadas exactas (nombre y
argumentos ya ajustados, con la frase armada por el código) y sólo en ese
turno; una opción que no se ofreció es «no». Con Claude, las llamadas de un
mensaje se arman con los `stream_event` antes de que Claude Code las pida por
MCP (probado con el `claude` de mentira; con el de verdad, falta). La
evaluación sigue eligiendo «una por una». Pruebas: `tests/test_lote.py`, una
en `test_claude.py`, y `prueba_ventana.py` (107 comprobaciones, con 12
acciones de a 10).

Retoque del usuario: con más de 4 tareas la lista se leía mal (tope fijo de
260 px, y cada tarea ocupa dos o tres renglones). Ahora la lista mide lo que
ocupan las primeras 10 y ése es su alto; más de 10, con barra. Con rutas
largas (dos renglones cada una), 398 px. En el camino: GTK le daba a la lista
menos de lo pedido (337 de 398) si sólo tenía máximo; los botones en un
`FlowBox` se medían en una fila y ocupaban dos (la charla no bajaba hasta
ellos: ahora una grilla de 2×2); y la vista no seguía a la tarjeta al crecer
porque el desplazamiento se hacía mientras GTK acomodaba (ver CLAUDE.md,
trampas). Si la ventana es tan baja que no entran 10, la lista se achica
para que se vea la tarjeta entera con los botones. `prueba_ventana.py`: 110
comprobaciones; en 9 corridas, una vez falló «lo que siguió llegando no la
arrastró hacia abajo» (Page Up), que no se repitió.

### 29/09: «los contactos que tengo sólo en la agenda de Cece»

El usuario lo pidió y Cece propuso la terminal: `sqlite3 …/memoria.sqlite3
".tables"` (con contraseña; además `sqlite3` no está instalado). Con Google,
`listar_contactos` reemplaza a `ver_contactos` y juntaba las dos fuentes sin
poder separarlas: el modelo no tenía herramienta. Ahora `listar_contactos`
tiene `de` (cece, google o vacío), que también sale del pedido («agenda de
Cece», «tu agenda», «sólo de Google»). Evaluación con la frase del usuario:
6/6, sin la terminal (`evaluaciones/2026-09-29-agenda-de-cece*`).

En la misma corrida, «hazme un listado de todos los mails…» cayó a 0/3: el
modelo pasaba `planilla=true` y contestaba «los tengo en una planilla» sin
decir ninguno. La planilla ahora sale sólo del pedido (o de que sean más de
25). Después, 2/3: la falla restante resumió «Ana García tiene mail y
teléfono» sin las direcciones.

### 29/09: cuánta batería gasta cada función

`scripts/medir_bateria.py` (nuevo): a batería, los watts salen de la
corriente y la tensión de BAT0, una lectura por segundo; cada función corre
~50 s y se compara con el reposo. Batería: 38 Wh (61 % de la de fábrica).
Reposo, con Ce.Ce abierta: ~8 W (unas 4,7 h). Ruido entre corridas: ±0,8 W.

- Modelo local escribiendo: 24 W (+16), 6,5 tokens/s a batería; ~12 s y
  ~0,14 % de batería por respuesta. Lo más caro, de lejos.
- Cargar el modelo: ~9 s, ~0,1 %. Cargado sin hacer nada: nada medible (la
  primera medición dio +3,7 W, justo después de 80 s de carga: era el calor).
- Whisper small: +5,7 W, 3,8 s por frase de 7 s (~0,016 %). base: 1,5 s por
  frase (~0,006 %), pero transcribe peor («mandalo un mail, alucía»).
- Piper: +4,3 W, 8,7 veces más rápido que el habla (~0,02 % por minuto dicho,
  sin contar los parlantes).
- Escucha continua, ya cargada y en silencio: +0,1 núcleos, dentro del ruido
  (≲0,5 W, ~1 % por hora), más una transcripción cada vez que alguien habla.
- Un núcleo al 100 %: +2,6 W (para convertir CPU en watts).

No se midió: Claude como cerebro (gastaría del plan; el modelo corre en los
servidores de Anthropic), la cancelación de eco y los parlantes.

Repetido (29/09, 14:58-15:17) con `medir_bateria.py` y el nuevo
`medir_bateria_resto.py`, **con la pantalla prendida** (las dos primeras
tandas se hicieron con la pantalla apagada y bloqueada: GNOME la apaga a los
5 min, y ahí el reposo baja 1-2 W y la ventana ni se dibuja; ahora los
scripts la mantienen prendida con `gnome-session-inhibit`, anotan el perfil
de energía y no arrancan con la pantalla bloqueada). Perfil «ahorro de
energía» en todas. Reposo ~8,2 W (38 Wh: ~4,6 h). Por encima del reposo:

- Modelo local escribiendo: +15 W, 6,4 tokens/s, ~10 s y ~0,11 % por
  respuesta. Cargarlo: ~8 s, ~0,1 %. Justo después de trabajar, +3 W un rato
  (la máquina caliente); cargado y frío, nada.
- Whisper por frase (7 s de audio): tiny 1 s (~0,004 %, transcribe mal),
  base 1,5 s (~0,007 %), small 3,7 s (~0,017 %), medium 9,7 s (~0,045 %,
  apenas mejor que small). Todos, +5 a +6,5 W mientras trabajan.
- Piper: +5,3 W, 8,6 veces más rápido que el habla: ~0,03 % por minuto dicho.
  Los parlantes suman ~0,5 W mientras suena.
- Escucha continua: +1 W (0,4 núcleos). Con cancelación de eco, dos tandas
  no coinciden (0,3 y 2,5 núcleos; hablando, 0,46): sin aclarar.
- Ventana: abierta, +0,6 W; mostrando una respuesta que llega, +1,5 W
  (0,44 núcleos), además del modelo.
- Claude como cerebro, internet y Google: dentro del ruido (±0,5 W). Claude
  contestó 33 preguntas cortas en dos tandas, ~2,8 s cada una; el plan quedó
  en 6 % de las 5 horas y 9 % de la semana.

### 29/09: la batería en los tres perfiles de energía

`scripts/medir_bateria_perfiles.py` (nuevo): junta `medir_bateria.py` y
`medir_bateria_resto.py` y los corre en ahorro, equilibrado y rendimiento
(`powerprofilesctl`, sin contraseña; vuelve al perfil de antes). Corrida
16:57-18:10 con `--sin-claude`, de 79 % a 51 % de batería, las 66 mediciones
con la pantalla prendida. Tabla en `evaluaciones/bateria-2026-09-29-1657/`.

**El perfil casi no cambia nada para Ce.Ce a batería.** Reposo 8,2-8,4 W en
los tres. Lo único que cambia: un núcleo solo al 100 % (ahorro lo limita:
+2,4 W contra +4,4) y cargar el modelo (8,4 s en ahorro, 5,5 en los otros).
El modelo escribiendo: +17 W en los tres, y en ahorro hasta más rápido (7,6
tokens/s contra 6,5): corrió primero, con la máquina fría; los otros, después
de 25 y 50 minutos de trabajo. Todo lo pesado parece topado por la batería o
por la temperatura, no por el perfil.

Se aclaró la cancelación de eco: +1,5-1,8 W con la escucha, contra +0,6-0,8
sin ella (las dos tandas de antes, con la pantalla apagada, no coincidían).
«Cargado, sin hacer nada» volvió a dar +3,7 W justo después de trabajar; en
frío, nada (ver arriba): es la máquina caliente.

### 29/09: mapas, fase 1 (OpenStreetMap y lugares guardados)

Plan en `PLAN.md` (Fase 10): modo A (OSM, y Google Maps en el navegador) de
fábrica; el modo B (Google Places y Routes con un interruptor) es la fase 3.
Hecho:

- `sysint/osm.py`: Nominatim (con `extratags`: horario, teléfono, web) y las
  rutas de FOSSGIS (auto, a pie, bici). Un pedido por segundo a Nominatim,
  lo consultado vale un día, `User-Agent` con el enlace al proyecto.
- `core/herramientas/mapas.py`, tema «mapas»: dónde queda, cómo llego (sin
  tráfico, y lo dice; en transporte público abre Google Maps), cuánto tardo
  ahora (el tiempo sin tráfico y Google Maps para el tráfico), horario y
  teléfono de un lugar (si OSM no los tiene, ofrece Google Maps), abrir en
  el mapa, ver, guardar (sin contraseña, no pisa, la dirección tiene que
  estar en el pedido) y borrar lugares (con contraseña).
- `core/herramientas/horarios.py`: los horarios de OSM en castellano, si
  está abierto ahora y cuándo cambia; `PH off` son los feriados; lo raro no
  se adivina.
- Lugares guardados en `memoria.sqlite3`, y en Preferencias → Memoria →
  Lugares: agregar (busca la dirección y la muestra para confirmar), la
  estrella para el predeterminado, borrar.
- «Dónde queda» ya no dispara la búsqueda en la web.

Prueba real contra OSM (una casa de ejemplo en Caballito): el Museo de
Bellas Artes con su horario y teléfono bien traducidos; farmacias cerca; en
bici al Planetario. Dos errores y sus arreglos: «¿cómo llego al Obelisco?»
iba a la **Terminal de Combis Obelisco** (se ordenaba sólo por cercanía:
ahora primero lo que se llama como lo pedido) y «el Obelisco» encontraba
**El Obelisco de Salta**, a 1413 km (ahora se busca sin el artículo). En esa
zona, OSM no tiene cargados los horarios de las farmacias: es lo que la
fase 2 tiene que medir.

Evaluación (qwen3:4b-instruct, 10 casos × 3, OSM simulado): 27/30; las 3
fallas, «¿a qué hora cierra la farmacia?»: `normalizar` lleva «cierra» a
«cerrá», el agente insistía con `cerrar_aplicacion` y el modelo prometía
«Cerraré la aplicación». Con ese disparador excluyendo «a qué hora», 3/3
(y «cierra Spotify» sigue 3/3) (`evaluaciones/2026-09-29-mapas*`).
`prueba_ventana.py`: 113 comprobaciones (los lugares en Preferencias).

### 30/09: mapas, fase 2 (cuánto le falta a OpenStreetMap)

Dos partes:

- **La cobertura de OSM**, medida (`scripts/cobertura_osm.py`, Overpass;
  sólo cuenta, sin nombres): en la Ciudad de Buenos Aires, de ~15.000
  comercios, **15 % tiene el horario y 11 % el teléfono** (6 % los dos). Lo
  mejor, museos, cines y teatros (60 % y 83 %), bancos (35 % con horario) y
  hospitales (47 % con teléfono); lo peor, almacenes y kioscos (8 % y 2 %),
  verdulerías y carnicerías (4 % y 3 %), farmacias (10 % y 8 %). Tabla en
  `evaluaciones/cobertura-osm-2026-09-30/resumen.md`. O sea: a «¿a qué hora
  cierra…?» OSM le va a fallar casi siempre, salvo lugares públicos.
  Overpass estaba muy cargado (504 y «Too Many Requests»): el script tiene su
  propia espera (la de `web.bajar`, 12 s, no alcanzaba), reintenta y espera
  entre consultas; se cortó la segunda corrida para no insistirle.
- **Lo que les falta en el uso real**, anotado solo: cada pedido de mapas
  deja en `memoria.sqlite3` (tabla `uso_de_mapas`) qué se pidió y qué faltó
  —horario, teléfono, tráfico, transporte público, lugar no encontrado—,
  **nunca el nombre ni la dirección**. Preferencias → Memoria → Lugares
  muestra el resumen de los últimos 30 días («Google habría servido en N»).
  Es lo que falta para decidir el modo B con números propios.

`prueba_ventana.py`: 113 de 115 con la pantalla bloqueada (las dos esperas
vencidas son eso: GNOME no dibuja; repetir desbloqueada).

### 30/09: lo que encontró el usuario probando los mapas

- **«¿Hay alguna farmacia cerca?» daba una a 1,5 km** (y el súper, a 1,3 km)
  habiendo una a 230 m (y un súper a 100 m): Nominatim no devuelve los más
  cercanos sino los primeros que encuentra, y se le pedían 5 en 5 km. Ahora
  lo genérico («farmacia», «el súper de a la vuelta»: `tipo_generico`) se
  busca en radios de 700 m, 2 km y 10 km, con hasta 50 resultados, y gana el
  más cercano. Un nombre propio, primero en 30 km (sin eso, «museo de bellas
  artes» traía nueve de otros países) y en el orden de relevancia de OSM.
- **El Museo Nacional de Bellas Artes no aparecía**: «museo de bellas artes»
  no coincidía con «Museo *Nacional* de Bellas Artes» y ganaba el de Salta,
  que se llama así. Ahora cuenta tener todas las palabras, y lo que está a
  más de 100 km va después de lo cercano. Con eso sale con su horario y su
  teléfono de OSM, sin buscar en la web.
- **Buscar el horario en la web** lo hacía Claude cuando OSM no lo tenía:
  queda como alternativa explícita (el resultado lo ofrece, diciendo de qué
  página salió), además de abrir Google Maps.
- **En auto, 9 minutos contra 21 de Google Maps** (el tráfico): el resultado
  pide aclarar que en la ciudad el tiempo real suele ser bastante más (a veces
  el doble) y ofrecer Google Maps con el tráfico.
- **Google Maps usaba otras direcciones** («Oi2 S.R.L., Doblas 262» y
  «Pedernera 848» por 850): se le pasaban las coordenadas y Google elegía el
  comercio de ese punto o el número de al lado. Ahora recibe la dirección
  escrita (`Sitio.en_maps`).
- **Borrar desde el panel la charla abierta** la dejaba en pantalla, sin
  guardar. Ahora pasa a una charla nueva, sin preguntar si guardarla.

Evaluación (6 casos de mapas × 2): 12/12. `prueba_ventana.py`: 114.
