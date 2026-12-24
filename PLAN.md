# Ce.Ce — Plan de trabajo

Documento de contexto para Claude Code. Leer antes de escribir código.

---

## 1. Qué es

Un asistente personal al estilo «JARVIS» para Ubuntu/GNOME, que se llama
**Cece**. Se le habla o se le escribe, entiende con un modelo de lenguaje **local**
y actúa sobre la computadora con herramientas.

Lo que se pidió, y que ordena todo lo demás:

1. **Modelo local, privado y gratuito.** Nada de la charla sale de la máquina.
2. **Toda acción destructiva se confirma por escrito, con contraseña numérica.**
   La contraseña acordada es la de fábrica; se cambia con `ce-ce --cambiar-pin`.
3. **Micrófono y salida de audio configurables, cada uno por su lado.** Cece puede
   hablar por unos auriculares Bluetooth mientras el resto de la computadora usa
   los parlantes, y escuchar por un micrófono distinto del predeterminado.
4. **Interfaz escrita**: se le puede pedir y hablar por escrito, y la ventana
   muestra la transcripción completa, tanto lo que se le dijo (escrito o dictado)
   como lo que contestó.
5. El asistente se llama **Cece**, y la carpeta y la aplicación, **Ce.Ce**.

---

## 2. Entorno objetivo

- Ubuntu con GNOME sobre **Wayland**, audio por **PipeWire**.
- Esta máquina: Intel Tiger Lake de 8 hilos, **30 GB de RAM**, Iris Xe y una
  NVIDIA Quadro T500 de **2 GB**. La GPU no alcanza para cargar un modelo de 4B
  entero: el modelo corre en CPU, o repartido entre CPU y GPU. Eso es lo que
  decide el tamaño del modelo de §3.
- Python 3.13 gestionado por uv.

---

## 3. Stack

| Capa | Elección | Por qué |
|---|---|---|
| Lenguaje | Python 3.13 (uv) | igual que Cece Personalizada |
| Cerebro | **Ollama** en `127.0.0.1:11434` | local, gratis, llamado a herramientas nativo, un comando para cambiar de modelo |
| Modelo | **`qwen3:4b-instruct`** (configurable) | ganó la comparación de 28 variantes: 100 % de acierto, 5,9 s por turno, 3,8 GB (REGISTRO.md, 21/09/2026) |
| Interfaz | GTK4 + libadwaita (PyGObject) | la de Cece Personalizada; se reutiliza el tema |
| Oído | `faster-whisper` + VAD Silero | copiado de Cece Personalizada |
| Boca | Piper, voz propia `es_AR-cece` | copiado de Cece Personalizada; la voz, con copia propia en `~/.local/share/ce-ce/voces` |
| Audio | GStreamer sobre PipeWire | `pipewiresrc`/`pipewiresink` con `target-object` eligen el dispositivo |
| Persistencia | TOML (config), SQLite (historial) | |
| Empaquetado | Flatpak | |

Medido el 21/09/2026 con `scripts/evaluar_modelos.py` (22 casos × 3 pasadas,
agente real, herramientas simuladas). Los que quedan como alternativa:

| Modelo | Acierto | Mediana por turno | Cuándo usarlo |
|---|---|---|---|
| **`qwen3:4b-instruct`** | 100 % | 5,9 s | el predeterminado |
| `granite4:7b-a1b-h` | 95 % | 6,0 s | reemplazo; escribe markdown y, sin herramienta, hace otra cosa |
| `qwen2.5:3b` | 86 % | 3,6 s | si hace falta más velocidad; falla en los pedidos de dos pasos |
| `qwen3:14b` | 100 % | 17,9 s | acierta todo, pero es lento para hablar |

**No usar `qwen3:4b` a secas**: en Ollama es la variante que razona siempre
(79 %, 91 s por turno). Ver CLAUDE.md, «Trampas encontradas».

Cambiar de modelo es `ollama pull <modelo>` y editar `cerebro.modelo` en la
configuración: el código no depende de cuál sea.

---

## 4. Relación con Cece Personalizada y MultiHerramientaLinux

Mismo criterio que usó Cece Personalizada con MHL: el core de voz se **copia y
adapta**, no se comparte como librería. Los módulos copiados **conservan nombre
de archivo y API**, para que extraer una librería común el día de mañana sea un
`git mv`, no un rediseño.

Lo que se copia, y cuándo:

| De Cece Personalizada | Fase | Divergencia esperada |
|---|---|---|
| `core/paths.py`, `logging_setup.py` | 1 (hecho) | ninguna |
| `core/config.py` (el patrón) | 1 (hecho) | secciones propias |
| `core/audio/` | 3 | `devices.py` tiene que listar **salidas**, no sólo fuentes |
| `core/speech/`, `lectura/frases.py`, `lectura/lector.py` | 3 | el lector recibe fragmentos del modelo, no de la pantalla |
| `core/dictation/`, `core/transcribe/` | 4 | el dictado va al chat, no a un pty |
| `ui/tema.py` | 2 | |

**Aviso de nombres**: «Cece» es también el apodo de Claude Code en Cece
Personalizada. Las dos aplicaciones usan carpetas distintas (`ce-ce` contra
`cece`). Cece Personalizada queda como la terminal de todos los días, con
mejoras; su dictado se va a usar poco, así que la activación por nombre no
choca en la práctica (decidido el 21/09/2026).

---

## 5. Arquitectura

Regla central, la misma de siempre: **el core no importa GTK**. Lo verifica
`tests/test_core_sin_gtk.py`.

```
ce_ce/
├── __main__.py       # comando `ce-ce`: consola (Fase 1) y --cambiar-pin
├── core/
│   ├── config.py     # TOML; nunca impide arrancar (salvo las reglas de §6 y §11)
│   ├── paths.py      # XDG; nunca rutas absolutas a mano
│   ├── conversacion.py  # la transcripción que se muestra: quién, qué, por dónde
│   ├── cerebro/      # motor (interfaz), ollama.py, factory.py, agente.py (el bucle)
│   ├── herramientas/ # base.py (qué es una), registro.py, sistema.py (las de fábrica)
│   ├── seguridad/    # pin.py (hash), guardian.py (confirmación escrita)
│   ├── audio/        # Fase 3: dispositivos, reproductor, captura
│   ├── boca/         # Fase 3: Piper por frases, interrumpible
│   ├── oido/         # Fase 4: VAD + Whisper
│   └── memoria/      # Fase 6
├── sysint/           # escritorio.py: gtk-launch, gio trash; después portales
└── ui/               # Fase 2: ventana de chat
```

El bucle del agente, que es el corazón (`core/cerebro/agente.py`):

```
mensaje (escrito o dictado)
      │
      ▼
┌─► modelo ── ¿pidió herramientas? ── no ──► respuesta (se muestra y se habla)
│                   │ sí
│                   ▼
│   ¿existe? ¿argumentos válidos? ¿la autoriza el guardián?
│                   │
└──── resultado ◄───┘            (tope: 8 vueltas)
```

Todo el sistema, visto desde afuera, es una máquina de estados:

```
DORMIDO ──«Cece…» / botón──► ESCUCHANDO ──fin de frase──► PENSANDO ──► HABLANDO ──► DORMIDO
                                 ▲                                         │
                                 └──────── te escuchó hablar (Fase 5) ─────┘
```

Invariantes:

- **El modelo nunca ejecuta nada**: pide, y deciden el registro y el guardián.
- Los motores se eligen por `cerebro.motor`, validado contra `MOTORES_VALIDOS`
  de `core/config.py`, que es la única fuente de verdad. Nada fuera de
  `factory.py` importa `MotorOllama`.
- El core informa por **callbacks planos** (`Oyente`); la UI los lleva a su hilo
  con `GLib.idle_add`. El agente bloquea: se lo llama desde un hilo de trabajo.
- Las herramientas que salen a internet **no existen** hasta que se decida lo
  contrario (§12).

---

## 6. Seguridad: confirmación escrita con contraseña

Pedido explícito: **toda acción destructiva exige confirmación ESCRITA con la
contraseña numérica**. Implementado en `core/seguridad/`.

Cómo se garantiza, regla por regla:

| Regla | Dónde |
|---|---|
| Qué es destructivo lo dice el código, no el modelo. Una herramienta nueva **es destructiva por defecto**: olvidarse de declararlo pide contraseña de más, nunca de menos. | `Herramienta.destructiva = True` |
| La frase de la confirmación la arma la herramienta con los argumentos reales («Mover a la papelera el archivo /home/…/x.pdf»). El modelo no la redacta: podría describir una cosa y pedir otra. | `Herramienta.describir` |
| La contraseña se pide en un **campo de texto** que se escribe a mano (en consola, `getpass`; en la ventana, un `Gtk.PasswordEntry`). | `Confirmador` |
| **La voz no puede confirmar nada.** Lo dictado entra al chat como un mensaje, y los mensajes nunca llegan al guardián. Decir la contraseña en voz alta no sirve, y ni siquiera se debería. | `guardian.py` |
| La contraseña **nunca entra al historial** que ve el modelo: no la puede repetir, ni leer en voz alta, ni filtrar. Lo prueba `test_la_contrasena_nunca_llega_al_modelo`. | `agente.py` |
| Se guarda como hash scrypt, nunca en claro. | `pin.py` |
| 3 intentos (configurable de 1 a 5); después, la acción se rechaza. Dejarlo vacío cancela. | `seguridad.intentos` |
| Ante cualquier duda, **no**: una excepción, un diálogo cerrado o un hash roto rechazan la acción. Un hash roto en la configuración **no** vuelve al de fábrica, sino que bloquea todo lo destructivo. | `guardian.py`, `config.py` |

Honestidad sobre el alcance: cuatro dígitos se prueban todos en segundos, así
que el hash evita que la contraseña quede a la vista, no que alguien con acceso
al archivo la adivine. Lo que protege de verdad es que haga falta **teclearla en
la interfaz**: ni el modelo ni una voz ajena pueden hacerlo.

Qué cuenta como destructivo (la regla para las herramientas futuras): borrar,
mover o sobrescribir archivos; ejecutar comandos de shell; cerrar o matar
procesos; apagar, reiniciar o suspender; instalar o desinstalar; cambiar la
configuración del sistema; mandar mensajes o correos en nombre del usuario.
Abrir una aplicación, leer una carpeta o decir la hora, no.

---

## 7. Audio: dispositivos elegibles

Pedido explícito: elegir **por qué micrófono escucha Cece** y **por qué salida
habla**, sin tocar lo que usa el resto de la computadora.

```toml
[audio]
microfono = "bluez_input.XX_XX_XX_XX_XX_XX.0"   # el de los auriculares: se puede hablar lejos
salida = "bluez_output.XX_XX_XX_XX_XX_XX.1"     # los auriculares Bluetooth
si_falta_la_salida = "callar"                   # o "predeterminada"
```

- Se guarda el **`node.name`** de PipeWire, que es estable; el serial cambia en
  cada sesión (lección de `devices.py` en Cece Personalizada). Vacío es «el
  predeterminado del sistema».
- La salida se fija con `pipewiresink target-object=<node.name>`, y el micrófono
  con `pipewiresrc target-object=<node.name>`. Es por stream: el predeterminado
  del sistema **no se toca**.
- Si los auriculares están apagados, por defecto Cece **se calla** y sigue sólo
  por escrito, con un aviso en la ventana. No sale a los parlantes sin que se lo
  pida `si_falta_la_salida = "predeterminada"`.
- **Todo se cambia desde la configuración, sin tocar código**: el micrófono, la
  salida y qué hacer si falta. Para casos puntuales —usar el micrófono de la
  notebook un rato— alcanza con editar `microfono` o elegirlo en preferencias.
- Al volver a conectarse, se retoma la salida elegida sin reiniciar: se escuchan
  los cambios con el `DeviceMonitor` de GStreamer.
- La elección se hace desde la ventana de preferencias, con dos desplegables que
  muestran el nombre legible («Auriculares WH-1000XM4») y guardan el `node.name`.

---

## 8. Diseño de la ventana (Fase 2)

```
┌──────────────────────── Ce.Ce ─────────────────────── ─ □ ✕┐
│  ● Dormida                          🔊 Auriculares   ⚙     │ ← estado, salida activa
├────────────────────────────────────────────────────────────┤
│                                                            │
│                         ⌨ Vos · 14:02                      │
│                 ┌──────────────────────────────┐           │
│                 │ ¿Qué hay en Descargas?       │           │
│                 └──────────────────────────────┘           │
│  Cece · 14:02                                              │
│  ┌──────────────────────────────────────┐                  │
│  │ Hay tres archivos: dos PDF y un zip. │                  │
│  └──────────────────────────────────────┘                  │
│    · Listó /home/…/Descargas                               │ ← acciones, discretas
│                         🎤 Vos · 14:03                     │ ← dicho, tal como se entendió
│                 ┌──────────────────────────────┐           │
│                 │ Borrá el zip                 │           │
│                 └──────────────────────────────┘           │
│  ┌─ ⚠ Cece quiere hacer algo que no se puede deshacer ───┐ │
│  │ Mover a la papelera el archivo                        │ │
│  │ /home/…/Descargas/viejo.zip                           │ │ ← la arma el código
│  │ Contraseña: [••••        ]  [Cancelar] [Autorizar]    │ │ ← Gtk.PasswordEntry
│  └───────────────────────────────────────────────────────┘ │
├────────────────────────────────────────────────────────────┤
│ [ Escribile a Cece…                          ] 🎤  ➤       │ ← Enter envía,
└────────────────────────────────────────────────────────────┘   Shift+Enter salta línea
```

- Cada mensaje del usuario lleva su **origen**: ⌨ escrito o 🎤 dictado. Lo
  dictado se muestra tal como lo entendió Whisper, antes de que Cece lo procese.
- La respuesta de Cece aparece **mientras se escribe** (streaming) y es la
  misma que se lee en voz alta.
- Las acciones (y las canceladas, tachadas) quedan en la transcripción.
- Mientras hay una confirmación abierta, el resto del chat espera: no se
  procesan otros mensajes hasta resolverla.
- Se ve sólo la charla en curso. Las **guardadas** están en un panel lateral
  (F9): se retoman con su transcripción y con la memoria de Cece, se renombran
  y se borran. Guardar es con Ctrl+S (pide nombre la primera vez); con el
  **autoguardado** prendido se guarda sola después de cada respuesta. Sin
  autoguardado, salir o cambiar de charla con cambios pendientes pregunta.
  Pensado para pocas charlas, una por trabajo. SQLite, `historial.sqlite3` en
  `XDG_DATA_HOME`; lo no guardado nunca llega al disco.

---

## 9. Fases

Cada fase termina con algo que se puede usar y un commit propio.

**Fase 1 — Cerebro por escrito, en consola. HECHA.** Ollama + bucle de agente + cuatro herramientas (fecha y hora, listar
carpeta, abrir aplicación, mover a la papelera) + guardián con contraseña.
`ce-ce` abre una consola de charla. Criterio de aceptación, con el modelo de
verdad:
- «¿Qué hora es?» usa `fecha_y_hora` y contesta bien.
- «Abrí la calculadora» la abre sin pedir nada.
- «Mandá a la papelera ~/prueba.txt» pide contraseña; con una equivocada tres
  veces no hace nada; con la correcta, la manda.
- Medido: 28 variantes con `scripts/evaluar_modelos.py`; ganó
  `qwen3:4b-instruct` (REGISTRO.md, 21/09/2026). Los tres criterios de arriba,
  comprobados con él en la consola real.

**Fase 2 — La ventana. HECHA.** Chat GTK4/libadwaita como el de §8: transcripción con
origen, streaming, tarjeta de confirmación con `Gtk.PasswordEntry`, indicador de
estado, historial en SQLite. La consola queda detrás de `ce-ce --consola`.
Además: cortar una respuesta (Esc o el botón, que pasa a «cortar»), «Nueva
charla» (Ctrl+N), el modelo precargado al abrir, y las acciones que se
autorizaron pero fallaron marcadas como no hechas. Comprobada con
`scripts/prueba_ventana.py` (23 comprobaciones, en los dos temas) y de punta a
punta con el modelo real. El indicador de la salida de audio queda para la
Fase 3, y el micrófono está en la barra pero desactivado hasta la 4.

**Fase 3 — La boca. HECHA.** Piper leyendo la
respuesta **por frases, mientras se genera**, con la voz propia `es_AR-cece`
(decidido por el usuario, 22/09/2026). Salida de audio elegible (§7) con su
página de preferencias (Ctrl+,). Callar con Ctrl+Shift+S, Esc o el botón que
aparece mientras habla. Si se pidió una acción, la voz espera al final del
turno, para no leer lo que el programa después corrige. El pedido de
contraseña se avisa por voz: «Para realizar esta tarea necesito confirmación
por clave escrita.» Ce.Ce tiene **su propia copia de todo**: el código de voz
(copiado de Cece Personalizada) y la voz, en `~/.local/share/ce-ce/voces`;
funciona aunque se borre el otro proyecto.

**Fase 4 — El oído, apretando para hablar. HECHA.**
Decidido por el usuario (22/09/2026): un botón alterna entre enviar solo lo
dictado y dejarlo en la caja para revisar; modelo `base`; atajo global Super+C,
que terminó siendo un atajo de GNOME y no el portal (ver CLAUDE.md). Lo que
sigue es el plan original. Micrófono elegible (§7), VAD +
Whisper, lo transcrito entra al chat como mensaje 🎤. Se activa con el botón
del micrófono o con un atajo global por el portal `GlobalShortcuts` (como MHL).
Cece no se escucha a sí misma: mientras habla, el micrófono se pausa.

**Fase 5 — «Cece…»: escucha continua. HECHA.**
Decidido por el usuario (22/09/2026): primero el camino simple (Whisper +
comparación tolerante, sin entrenar nada), la palabra es sólo «Cece», se
intenta la cancelación de eco y se mide, y la escucha se apaga al pasar a
batería. Con el micrófono abierto, cada frase pasa por `core/despertar.py`:
sólo la que empieza llamándola vale como pedido. Llamarla sin pedir nada la
deja esperando la frase siguiente. **Interrupción**: apenas el VAD oye una voz,
Cece se calla (`on_speech` del servicio de dictado). Con parlantes se levanta
la cancelación de eco de PipeWire (`sysint/eco.py`), que mientras dura le
cambia los nodos: habla por `ce-ce-salida` y graba de
`ce-ce-microfono-limpio`. Medido en `scripts/medir_eco.py` y
`scripts/medir_despertar.py`; los números, en REGISTRO.md.

**Fase 6 — Memoria y avisos. HECHA.**
Decidido por el usuario (22/09/2026): memoria **global** (los datos sobre él
valen en todas las charlas; cada charla guardada ya tiene su contexto);
`recordar` no pide contraseña porque se ve en la charla, `olvidar` sí; Cece
**sigue viva con la ventana cerrada** y puede arrancar con la sesión, las dos
cosas configurables en Preferencias; primero recordatorios y batería baja, y
al final «avisame cuando termine».
- Memoria: `core/memoria.py` (SQLite, tope de 20 datos) y las herramientas
  `recordar`/`olvidar`. Los datos, con su número, van al final del prompt de
  sistema en cada pedido.
- Avisos: `crear_recordatorio` (minutos u hora; la cuenta la hace el código),
  `ver_recordatorios`, `cancelar_recordatorio`, batería baja con umbral
  configurable, y `avisar_cuando_termine` (un programa o las descargas del
  navegador). Suenan por voz, quedan escritos en la charla y, si la ventana no
  está a la vista, llegan como notificación.
- Segundo plano: cerrar la ventana la esconde; Ctrl+Q sale del todo;
  `--segundo-plano` arranca sin ventana (lo usa `~/.config/autostart`).

**Fase 7 — Empaquetado: instalación nativa. HECHA.**
Decidido por el usuario (23/09/2026): **nativa, no Flatpak**. Cece actúa sobre
toda la computadora (archivos de la carpeta personal, aplicaciones y procesos
del sistema, PipeWire), y una caja de Flatpak con todos esos agujeros no
protegería casi nada. Flatpak queda para si algún día se comparte.
- `ce-ce --instalar` (desde el repositorio) copia todo a
  `~/.local/share/ce-ce/app`, con **su propio Python**: lo instalado no depende
  del repositorio ni de uv. Las versiones salen de `uv.lock`.
- Entrada en el menú con el ícono «CC», `~/.local/bin/ce-ce`, y Super+C y el
  arranque con la sesión pasan a apuntar a lo instalado.
- `ce-ce --actualizar` y **aviso de versión nueva** (pedido del usuario): la
  instalada mira el repositorio con git (sin internet) al abrir y cada 6 horas.
- `ce-ce --desinstalar` pregunta aparte por los datos y, dos veces, por la voz
  `es_AR-cece`, que no se puede volver a bajar.
Ollama sigue **afuera**, como servicio del sistema.

**Fase 8 — Muchas funciones, pocas cosas «no disponibles».**
Pedido del usuario (23/09/2026): preparar funciones diversas e intentar no dejar
pedidos sin respuesta. Decidido por él:
- **Internet**: clima (Open-Meteo), buscar en la web (DuckDuckGo), el dólar
  (dolarapi.com), Wikipedia, leer una página y consultarle a Claude (abre
  claude.ai con la pregunta escrita). Sólo viaja la consulta; se marca con 🌐;
  se apaga desde Preferencias.
- **Terminal**: dos tipos de comandos, cada uno con su preferencia. Los de sólo
  lectura (una lista cerrada, con reglas por comando): sin contraseña de
  fábrica. Los que modifican: con contraseña de fábrica, mostrando el comando
  exacto; ponerlos sin contraseña pide la contraseña (24/09/2026). Nunca sudo.
- **Contraseña** sólo para lo irreversible o lo peligroso aunque se deshaga:
  apagar, reiniciar, cerrar sesión, cerrar una aplicación, vaciar la papelera,
  mover una carpeta entera, borrar una lista, comandos que modifican.
- **Mensajes**: mails y WhatsApp quedan escritos; los manda el usuario.
Además: volumen, brillo, modo oscuro, no molestar, Wi-Fi, Bluetooth, estado de
la computadora y de la red, bloquear, suspender, portapapeles, capturas,
aplicaciones abiertas, música (MPRIS), buscar archivos y dentro de ellos,
abrir, copiar, mover, carpetas, papelera, cuentas exactas, fechas y listas.
Son 55 herramientas: un **enrutador** elige cuáles ofrecer en cada pedido
(`core/cerebro/enrutador.py`).

**Fase 9 — Claude como cerebro, con el plan del usuario.**
Pedido del usuario (24/09/2026): poder pensar con Claude, **sólo si gasta de
los límites de su plan Pro o Max**, nunca crédito aparte. La API se cobra por
separado, y Anthropic no deja que un programa de terceros ofrezca el inicio de
sesión de claude.ai (documentación del Agent SDK). Lo que sí usa el plan es
Claude Code, con la cuenta del usuario, que se puede usar desde un programa:
Cece le habla a su `claude` instalado (`core/cerebro/claude.py`).
- Opcional y **apagado de fábrica**: la charla sale de la computadora. Se
  prende en Preferencias → General → Cerebro; el subtítulo de la ventana dice
  quién piensa.
- Las herramientas son **sólo las de Cece**, por MCP y con el mismo guardián:
  lo destructivo sigue pidiendo la contraseña escrita.
- Si Claude no está, la cuenta no es Pro o Max, se agota el plan o empezaría a
  usar crédito extra, **contesta el modelo local** y se avisa una vez.
- Uso personal: antes de ofrecerlo a otros en un proyecto publicado, conviene
  confirmar con Anthropic que esta forma de usar Claude Code está permitida.

---

## 10. Riesgos conocidos, antes de tropezar

- **Un modelo de 4B se equivoca.** Elige la herramienta que no es, inventa
  argumentos o anuncia que hizo algo que no hizo. Mitigaciones ya puestas:
  validación estricta de argumentos con el error devuelto al modelo, tope de 8
  vueltas, prompt que prohíbe inventar resultados, y la acción real que se
  muestra en la transcripción (lo que dice Cece y lo que hizo se pueden
  comparar). Lo que no se puede mitigar se mide en la Fase 1.
- **La latencia en CPU.** Entre Whisper, el modelo y Piper, un turno puede
  pasar de tres segundos. La respuesta es hacer streaming en cada etapa (el
  modelo emite fragmentos, se corta por frases y Piper arranca con la primera),
  no un modelo más chico por reflejo.
- **El micrófono de unos auriculares Bluetooth baja la calidad del audio.**
  Es el uso elegido (permite hablar lejos de la pantalla), pero abrirlo cambia
  el perfil de A2DP a HFP: mientras esté abierto, todo lo que suena en los
  auriculares pasa a mono y con calidad de teléfono. Consecuencias a manejar:
  en la Fase 5, con escucha continua, el micrófono queda abierto siempre, y la
  música en los auriculares se va a oír mal. Medirlo, y si molesta, evaluar
  abrir el micrófono sólo al detectar la activación o usar un auricular con
  códec que soporte micrófono y buena calidad a la vez (LE Audio, mSBC).
- **Whisper no conoce la palabra «Cece».** Puede transcribir «Sese», «CC», «Ce
  Ce» o «Cecé». La activación por nombre necesita comparar con tolerancia, o un
  modelo de palabra de activación entrenado para «Cece» (openWakeWord; hay
  experiencia de entrenamiento en `CecePersonalizada/entrenamiento/`).
- **Ollama escucha en todas las interfaces si alguien exporta
  `OLLAMA_HOST=0.0.0.0`.** Eso expondría el modelo a la red local. Hay que
  dejarlo en `127.0.0.1`, que es su valor por defecto.
- Las trampas de GStreamer, Piper y Whisper documentadas en los CLAUDE.md de MHL
  y de Cece Personalizada **siguen valiendo** cuando se copien esos módulos.

---

## 11. Decisiones cerradas (no reabrir sin que se pida)

- **Modelo local con Ollama.** Nada de APIs en la nube, ni siquiera como
  respaldo. `config.py` **descarta** cualquier `cerebro.direccion` que no sea de
  esta máquina: la charla no puede salir por un error de tipeo. **Única
  excepción, pedida por el usuario (Fase 9)**: Claude por Claude Code con su
  plan Pro o Max, que él prende a mano; el local queda de respaldo.
- **Confirmación escrita con contraseña numérica** para toda acción destructiva,
  con las reglas de §6. La voz nunca confirma.
- Micrófono y salida **elegibles por separado**, guardados por `node.name` y
  cambiables desde la configuración sin tocar código. El uso habitual es
  micrófono y salida de los auriculares Bluetooth.
- Si falta la salida elegida, Cece **se calla** (`audio.si_falta_la_salida`).
- **Interfaz escrita con transcripción completa**, con el origen de cada mensaje.
- El asistente se llama **Cece**, también como palabra de activación: el dictado
  de Cece Personalizada se usa poco y no hace falta evitar el choque. Aplicación «Ce.Ce», comando `ce-ce`, paquete
  `ce_ce`, app-id `io.github.Luckcastell.CeCe`, carpetas XDG `ce-ce`.
- GTK4 + libadwaita, como Cece Personalizada.
- El core de voz se copia de Cece Personalizada, no se comparte como librería.
- Código y comentarios en español.

---

## 12. Decisiones pendientes

- **Fase 5, resuelta el 22/09/2026**: quedó el camino simple (Whisper +
  comparación tolerante). Despierta el 94 % de las veces que la llaman y
  ninguna de más, y cuesta 6 % de un núcleo. El modelo openWakeWord entrenado
  queda como carta guardada: se puede entrenar en esta misma máquina, en CPU
  (~16 GB de descarga y 3-4 h), y sólo valdría la pena para bajar ese 6 % o si
  aparecieran despertares de más en el uso diario.
- **Más adelante**: si se suman herramientas que salen a internet (el clima,
  buscar en la web). Rompen la regla de que nada sale de la máquina, así que
  cada una se decide a mano, y quedarían marcadas en la interfaz.


**Fase 10 — Los servicios de Google, y mapas.**
Pedido del usuario (26-27/09/2026), después del informe de las APIs de Google
Cloud: OneDrive y Google Drive (hechos), Google Calendar y Tasks (hechos, en la
misma cuenta de Google) y Gmail para mandar, con los contactos de Google
(hecho, 28/09/2026). Pendiente: **mapas mezclando OpenStreetMap y Google Maps**: OpenStreetMap
para lo que puede (dónde queda un lugar, distancias y rutas sin tráfico),
gratis y sin clave; Google Maps (Places, Routes) sólo para lo que no (horarios
y teléfonos de comercios, tráfico en tiempo real), con clave restringida, tope
de consultas y alerta de gasto. Descartado: Weather, Time Zone y Air Quality
de Google (ya lo cubre Open-Meteo), la voz y el dictado de Google (no hay
voces argentinas; Whisper y Piper son locales) y Keep, Meet y Chat (no andan
con Gmail personal).

**Plan de mapas (29/09/2026)**, acordado con el usuario:

- **Dos modos, con un interruptor** en Preferencias → Cuentas → Mapas,
  «Usar Google Maps (tráfico, horarios y teléfonos)», **apagado de fábrica**:
  - *Apagado (A)*: OpenStreetMap —Nominatim para dónde queda, las rutas de
    FOSSGIS (auto, a pie, bici) para distancia y tiempo sin tráfico, Overpass
    para horarios y teléfonos cargados en OSM— y abrir Google Maps en el
    navegador para lo demás (tráfico, colectivo, lo que OSM no tenga). Gratis,
    sin clave ni facturación.
  - *Prendido (B)*: lo mismo, más Google Places (New) y Routes cuando OSM no
    tiene el dato o piden el tráfico. Necesita clave y facturación activada
    en Google Cloud (Google la exige aunque no se cobre). Prenderlo **pide la
    contraseña** (puede costar plata); apagarlo, no. Sin clave, con la clave
    rechazada o con el tope alcanzado, trabaja como A y lo dice.
  - Las herramientas son las mismas en los dos modos (el interruptor se mira
    en cada pedido): cambia de dónde sale el dato, no qué se ofrece.
- **Topes de Google (modo B)**: cuotas diarias en la consola por debajo del
  cupo gratis de cada consulta (tope duro: con eso no cobra), alerta de
  presupuesto (sólo avisa) y un contador propio por día y por mes; subir el
  tope propio pide la contraseña. La clave en un archivo 0600, no en
  `config.toml`. Sólo los campos necesarios (el precio depende de los
  campos); nunca reseñas.
- **Lugares guardados**: en Preferencias, una lista de lugares con nombre
  («casa», «trabajo», «facultad») y dirección, uno marcado como
  **predeterminado** (el origen si el pedido no dice otro). Al agregar uno se
  busca la dirección una vez y se muestra lo encontrado para confirmar; se
  guardan las coordenadas (después no hace falta volver a buscarla). Van en
  `memoria.sqlite3`, como los contactos. También por la charla: «guardá esta
  dirección como trabajo» (sin contraseña) y borrar uno (con contraseña,
  como un contacto). El pedido nombra el lugar («desde el trabajo»,
  «¿cuánto tardo de la facultad a casa?»).
- **Ubicación del dispositivo** (GeoClue): se usa como origen sólo si es
  precisa (menos de ~1 km); si no, el lugar predeterminado; si no hay
  ninguno, Cece pregunta. Siempre dice desde dónde calculó. Hoy da ±25 km
  (sólo por la IP): la base de Wi‑Fi de Mozilla cerró en 2024; BeaconDB la
  reemplaza pero hay que configurarla con `sudo` y probar su cobertura.
- **Herramientas** (tema «mapas», todas `internet=True` y de sólo lectura):
  `donde_queda`, `como_llego` (distancia y tiempo, con el medio),
  `cuanto_tardo_ahora` (tráfico: Google en B; en A, el tiempo sin tráfico y
  abrir Google Maps), `datos_de_un_lugar` (horario, teléfono, si está
  abierto) y `abrir_en_el_mapa`. «Dónde queda» deja de ir a Wikipedia salvo
  lo que no es un lugar puntual; «el teléfono de X» es un contacto si X lo
  es, y si no un comercio.
- **Fases**: 1) modo A y los lugares guardados; 2) usarlo y ver cuánto falta
  de horarios y teléfonos en OSM; 3) modo B, con el interruptor, la clave,
  los topes y el contador; 4) la ubicación del dispositivo, si se consigue
  precisión.
