# CLAUDE.md

Guía para Claude Code (claude.ai/code) al trabajar en este repositorio.

**Ce.Ce** es un asistente personal al estilo «JARVIS» para Ubuntu/GNOME, que se
llama **Cece**. Se le habla o se le escribe, piensa con un modelo **local**
(Ollama) —o, si el usuario lo prende, con Claude por Claude Code y su plan Pro
o Max— y actúa sobre la computadora con herramientas. Toda acción destructiva
pide la contraseña **por escrito**.

Ojo con el nombre: en Cece Personalizada, «Cece» es el apodo de Claude Code.
Acá es el asistente. Son dos proyectos distintos que conviven en `~/Datos`.

Leer `PLAN.md` antes de escribir código: ahí están el alcance, las fases, las
reglas de seguridad (§6) y las decisiones cerradas (§11). Lo hecho día a día y
lo pendiente, en `REGISTRO.md`.

## Cómo responderme

Dos reglas, en este orden de prioridad:

1. **Contestar todo lo que se preguntó, sin omitir nada.** Si la consigna tiene
   varias partes, cada una lleva respuesta. La única excepción es cuando hace
   falta dejar algo de lado para concentrarse en un punto puntual de la pregunta.
2. **Contestar breve y conciso.** Sin preámbulos, sin repetir la pregunta, sin
   resumir al final lo que ya se dijo. Cede sólo si la pregunta pide desarrollo
   (una explicación, un repaso largo) o si acortar chocaría con la regla 1: ante
   la duda, completo antes que corto.

## Comandos

```bash
uv sync                                      # entorno (crea .venv con Python 3.13)
uv run ce-ce                                 # la ventana de charla
uv run ce-ce --consola                       # la charla en la terminal (también sin sesión gráfica)
uv run ce-ce --cambiar-pin                   # cambiar la contraseña de las acciones destructivas
uv run pytest                                # tests sin modelo ni hardware
uv run pytest -m modelo                      # los que hablan con Ollama de verdad
uv run ruff check . && uv run ruff format .  # lint y formato
uv run mypy                                  # tipos (strict en core/ y sysint/)
uv run python scripts/evaluar_modelos.py <modelo>…   # comparar modelos (ver evaluaciones/)
```

Prueba que abre la ventana de verdad y por eso no entra en `pytest`. No usa
Ollama ni toca el historial real, y corre aunque haya un Ce.Ce abierto:

```bash
uv run python scripts/prueba_ventana.py --tema claro   # 114 comprobaciones y capturas en /tmp/ce-ce-capturas
```

El doble clic en las barras no se puede probar sin un clic de verdad: esta
prueba **mueve el mouse** (con `ydotool`) y pide un clic en la ventana de
prueba cuando aparece la notificación. Tiene un control: sin los bloqueos,
la ventana se tiene que restaurar.

```bash
uv run python scripts/prueba_doble_clic.py   # doble clic real en la cabecera, la barra y la caja de escribir
```

Mediciones con audio de verdad (suenan por los parlantes; no entran en `pytest`):

```bash
uv run python scripts/medir_eco.py         # ¿se oye a sí misma? con y sin cancelación
uv run python scripts/medir_despertar.py   # ¿despierta con «Cece»? ¿despierta de más? y qué CPU cuesta
uv run python scripts/comparar_dictado.py  # los modelos de Whisper, con ruido y sin ruido
```

### La voz

Piper con la voz propia `es_AR-cece`, entrenada en Cece Personalizada: siempre
la época más nueva (hoy la 176). **Ce.Ce
tiene su copia** en `~/.local/share/ce-ce/voces` (datos, no caché: no se puede
volver a bajar de ningún lado) y no depende de aquel proyecto. Si falta, el
error lo dice y explica dónde copiarla; las voces del catálogo de Piper
(`es_AR-daniela-high`, `es_MX-claude-high`) se bajan solas la primera vez.

```bash
uv run python scripts/anunciar_fin.py qwen3:4b-instruct   # el aviso de fin, con la voz de Ce.Ce
uv run ce-ce --instalar-atajo    # Super+C para hablarle a Cece desde cualquier ventana
uv run ce-ce --dictar            # lo que ejecuta Super+C
uv run ce-ce --segundo-plano     # arrancar sin ventana (lo usa el inicio de sesión)
```

### Instalada (Fase 7)

```bash
uv run ce-ce --instalar          # desde el repositorio: copia propia en ~/.local/share/ce-ce/app
ce-ce --actualizar               # instala lo que haya en el repositorio (también lo ofrece la ventana)
ce-ce --desinstalar              # pregunta aparte por los datos y por la voz
```

Lo instalado tiene su propio Python (copia del de uv) y sus dependencias de
`uv.lock`; no lee nada del repositorio salvo para actualizar. Cada versión va
en `versiones/<fecha>-<commit>` y `actual` es un enlace que se cambia al final:
se conservan la actual y la anterior, porque una Cece abierta sigue usando la
suya.

### Ollama, el cerebro

No viene con el proyecto: es un servicio del sistema. Instalación y modelo:

```bash
curl -fsSL https://ollama.com/install.sh | sh   # pide sudo; deja un servicio systemd
ollama pull qwen3:4b-instruct                   # ~2,5 GB, el predeterminado
ollama list                                     # comprobar que está
```

El modelo predeterminado salió de comparar 28 variantes (REGISTRO.md, 21/09/2026;
detalle en `evaluaciones/2026-09-21/resumen.md`). Para cambiarlo, `cerebro.modelo`
en `~/.config/ce-ce/config.toml`; antes de elegir otro, correrle
`scripts/evaluar_modelos.py`.

Escucha en `127.0.0.1:11434`. **No** exportar `OLLAMA_HOST=0.0.0.0`: expondría el
modelo a la red local. `core/config.py` rechaza cualquier dirección que no sea de
esta máquina.

## Arquitectura

Regla central: **el core no importa GTK**. Lo verifica `tests/test_core_sin_gtk.py`.

- `core/cerebro/agente.py`: el bucle. El modelo **pide** herramientas; ejecutarlas
  o no lo deciden `Registro` y `Guardian`, en código.
- `core/cerebro/ollama.py`: el motor, con `urllib` y sin dependencias. La
  conversión de mensajes y de llamadas son funciones sueltas, probadas sin Ollama.
- `core/herramientas/`: `base.py` define qué es una herramienta, `sistema.py`
  trae las de fábrica (fecha y hora, listar carpeta, abrir aplicación, crear y
  leer archivos, mandar a la papelera). `leer_archivo` lee también planillas
  (`planillas.py`: .ods, .xlsx, .csv, sin dependencias) y filtra líneas con
  `contiene` (sin eso, Cece pedía la terminal: `unzip | sed | grep`). Crear y leer se limitan a la carpeta
  personal y a lo que no está oculto; crear nunca sobrescribe. Lo que toca el
  sistema va en `sysint/escritorio.py`.
- `core/seguridad/`: `pin.py` (hash scrypt) y `guardian.py` (la confirmación).
  **Varias acciones con contraseña pedidas juntas** (29/09/2026): si el
  modelo pide dos o más en un mismo mensaje, antes de ejecutar se elige
  «una por una», «de a 10» (si son más de 10) o «todas juntas»
  (`PedidoConfirmacion.elegir`, `TarjetaDeEleccion`), y cada grupo lleva una
  contraseña con todas sus acciones en la lista (`acciones`). El lote lo arma
  `Agente._preparar_lote` (lo que no pasa `comprobar` no entra); lo
  autorizado vale sólo para esas llamadas exactas (nombre y argumentos ya
  ajustados) y sólo en ese turno. Con Claude, las llamadas de un mensaje se
  arman de los `stream_event` (`_LlamadasDelMensaje`) antes de que lleguen
  por MCP. La elección también es un botón (o un número en la consola),
  nunca la voz.
- `core/conversacion.py`: la transcripción que muestra la ventana, con el
  origen (escrito o voz) de cada mensaje y cómo terminó cada acción.
- `core/charla.py`: lo único que usa la ventana. Junta agente, transcripción e
  historial, parte la respuesta en mensajes alrededor de cada acción, y deja
  cortar. Avisa por un `OyenteDeCharla` **desde el hilo de trabajo**.
- `core/seguridad/puente.py`: el agente espera la contraseña en su hilo; la
  tarjeta de la ventana contesta desde el de la interfaz.
- `core/historial.py`: las charlas **guardadas**, en SQLite, con su
  transcripción y la memoria del modelo (para retomarlas con contexto). Lo no
  guardado vive en memoria y no llega al disco.
- `ui/ventana.py`, `ui/mensajes.py`, `ui/estilo.py`: la ventana. `_OyenteGtk`
  lleva cada aviso de la charla al hilo de GTK con `GLib.idle_add`.
- `ui/charlas.py`: el panel de charlas guardadas (F9) y los diálogos de
  guardar, renombrar, borrar y «¿guardar antes de salir?».
- `core/voz.py`: qué se dice y cuándo (frase por frase, retener en los pedidos
  de acción, el aviso de la contraseña, callar). Se prueba con un lector de
  mentira. `ui/voz.py` le da el de verdad: carga Piper en segundo plano y
  vigila las salidas con un `DeviceMonitor`. `ui/preferencias.py`, la ventana
  de preferencias, en seis páginas: Voz, Cerebro (Ollama y Claude), Permisos
  (cambiar la contraseña, intentos, internet, terminal), Cuentas (Spotify,
  Super+C, Claude Code), Memoria (recuerdos, recordatorios, listas, agenda) y
  General. Lo que baja la guardia pide la contraseña (`_con_contrasena`).
- `ui/tema.py`: oscuro, claro o el del sistema (`general.tema`), **sólo la
  ventana de Cece**. Se aplica al arrancar, antes de la ventana. Se elige en
  Preferencias → General y en el menú ☰ (los mismos tres botones, siempre
  juntos: `ventana.cambiar_tema`, `_mostrar_tema`), y por la voz: la
  herramienta `modo_oscuro` tiene `de` = `computadora` (todo el escritorio,
  por gsettings) o `cece`; **sin `de`, no cambia nada y pide que se pregunte**
  cuál (pedido del usuario: preguntar salvo que se entienda por contexto).
- `ui/dictado.py`: el dictado. Precarga Whisper, abre el micrófono elegido
  (si no está, avisa en vez de grabar de otro) y entrega cada frase; la
  ventana la manda sola (una frase, un mensaje, 🎤) o la deja en la caja,
  según el botón de la barra. Mientras escucha, la voz está en pausa.
  Super+C es un atajo de GNOME (`sysint/atajo_gnome.py`, `ce-ce
  --instalar-atajo`) que ejecuta `ce-ce --dictar`; ese comando le avisa a la
  ventana abierta por D-Bus (acción `app.dictar`) o la abre y escucha.
- `core/memoria.py`: lo que Cece recuerda entre charlas (global, tope de 20) y
  los recordatorios, en `memoria.sqlite3`. Sus herramientas están en
  `core/herramientas/memoria.py`; los datos, con su número, se suman al final
  del prompt de sistema en cada pedido (`Agente(recuerdos=…)`).
- Avisos (Fase 6): `core/avisos.py` decide qué decir (recordatorio a tiempo o
  pasado, batería baja una vez por bajada) y `ui/avisos.py` tiene el reloj.
  `core/vigilancia.py` + `core/herramientas/vigilar.py`: «avisame cuando
  termine» un programa o una descarga (`sysint/procesos.py`). La ventana los
  muestra, los dice y, si no está a la vista, los notifica
  (`sysint/notificaciones.py`).
- Segundo plano: con `general.seguir_al_cerrar`, cerrar la ventana la esconde
  y `app.salir` (Ctrl+Q) pone `ventana.saliendo` antes de cerrarla de verdad.
  Si hace falta la contraseña con la ventana escondida, aparece.
  `sysint/autoarranque.py` escribe o borra `~/.config/autostart/<APP_ID>.desktop`
  según Preferencias.
- `sysint/instalacion.py`: instalar, actualizar y desinstalar (Fase 7), y
  `version_nueva()`, que `ui/actualizacion.py` mira para ofrecer actualizar.
  `sysint/comando.py` prefiere el `ce-ce` instalado: Super+C y el inicio de
  sesión nunca apuntan al repositorio si hay una instalación. El ícono viaja
  con el código en `ce_ce/datos/`.
- **Las 55 herramientas** (Fase 8) están por tema en `core/herramientas/`:
  `equipo.py` (sonido, pantalla, redes, estado, energía, portapapeles,
  aplicaciones, música), `archivos.py`, `internet.py` (y el navegador),
  `mensajes.py`, `terminal.py`, `calculos.py`, `listas.py`, además de las de
  antes. `todas.py` las arma por tema; lo que toca el sistema está en
  `sysint/equipo.py`, `sysint/musica.py` (MPRIS), `sysint/web.py`.
- `core/cerebro/enrutador.py`: en cada pedido se ofrecen **sólo** las fijas
  (fecha, archivos básicos, cuentas, memoria, recordatorios; siempre primero,
  así Ollama reusa lo leído), las del tema que nombra el pedido, las de los
  dos pedidos anteriores y, si nada encaja, internet y la terminal. Todas
  juntas ocupaban 5.709 tokens de 8.192.
- `core/cerebro/claude.py` (Fase 9): **Claude como cerebro**, opcional
  (`[claude] usar`). `AgenteConClaude` envuelve al `Agente` local con su misma
  interfaz: la charla y la consola usan siempre ese. Con Claude prendido, un
  `claude -p` abierto toda la charla (stream-json por stdin/stdout), con
  `--tools ""` (ninguna herramienta de Claude Code) y las de Cece servidas
  por MCP desde un servidor HTTP en 127.0.0.1 con token. Cada llamada se pasa
  al hilo de la charla y corre con `Agente.ejecutar`: mismo guardián, misma
  contraseña, misma transcripción. La memoria es la del local
  (`Agente.anotar`); lo que Claude no vio le llega como contexto. Si no hay
  `claude`, la cuenta no es Pro/Max, se agota el plan o aparece
  `isUsingOverage`, contesta el local y se avisa (`al_avisar`, opcional en
  el oyente). Se prueba con un `claude` de mentira (`tests/test_claude.py`);
  `evaluar_modelos.py claude:sonnet` mide con Claude de verdad (gasta del plan).
- **La nube** (26/09/2026): `core/herramientas/nube.py` tiene las herramientas
  (buscar, ver carpeta, abrir, bajar, subir, renombrar o mover, compartir,
  borrar), iguales para
  todas las nubes, y el protocolo `Nube`. **Compartir y borrar piden la
  contraseña; subir no** (decidido por el usuario). Todo es `internet=True`.
  La nube sale del pedido (`_de_que_nube`): si hay dos conectadas y no se
  nombra, se pregunta. **Cece trabaja en la carpeta `CeCe`** de cada nube
  (`CARPETA_DE_CECE`, pedido del usuario): subir, ver y buscar van ahí (subir
  la crea), y un archivo sin ruta tiene que estar ahí o en sus subcarpetas;
  si está afuera, no se toca y se dice dónde está. «En todo el Drive», «la
  raíz» (`_de_la_carpeta`) o una ruta con «/» adelante («/Facultad/final.pdf»)
  sacan a Cece de su carpeta; una carpeta nombrada sin «/» se busca primero
  dentro de `CeCe`. Si hay varios archivos con ese nombre, se pregunta
  cuál (y lo encontrado vale 2 min: la contraseña se pide con la ruta a la
  vista). `sysint/onedrive.py`: Microsoft Graph con **dos fuentes de acceso**,
  Cuentas en línea de GNOME (`OAuth2Based.GetAccessToken` por D-Bus, sin
  registrar nada) o una app propia (Client ID, PKCE, `onedrive.json` 0600);
  si están las dos, manda la propia. `sysint/oauth.py`: el inicio de sesión
  en el navegador para apps de escritorio, para OneDrive y Google Drive.
  **Ubuntu 26.04 sacó el Drive de GNOME** (`gvfs-backends`: «Drop google
  backend»): `sysint/google_drive.py` va con app propia (proyecto de Google
  Cloud, cliente «de escritorio», **en producción**: en prueba el acceso
  vence cada 7 días). El secreto se guarda con el acceso, no en
  `config.toml`. Drive no tiene rutas: se arman subiendo por los padres. Los
  documentos de Google se exportan (.docx, .xlsx, .pptx). **Borrar es
  `trashed: true`, nunca `DELETE`** (que borra sin vuelta).
- **Google Calendar y Tasks** (27/09/2026): `core/herramientas/agenda.py`
  (ver la agenda, agendar, borrar un evento con contraseña; ver, agregar y
  completar tareas) y `sysint/google_agenda.py`. **Una sola cuenta de Google
  para Drive, Calendar y Tasks** (`sysint/google.py`, `google.json`): los
  permisos van juntos, así el vencimiento semanal es una reconexión.
  `falta_permiso` avisa si un acceso viejo no tiene alguno (hay que prender
  la API en el proyecto y Reconectar). **Se leen todos los calendarios
  visibles** en Google Calendar, no sólo el principal (un evento del jueves
  estaba en otro y Cece dijo «no tenés nada»): hace falta el permiso
  `calendar.calendarlist.readonly`; sin él, sólo el principal. Lo nuevo se
  agenda en el principal. «Agenda» sola es la de contactos;
  «agendame» y «¿qué tengo mañana?» son Calendar; los recordatorios de Cece
  siguen siendo de Cece.
- **Gmail** (28/09/2026): `mandar_mail` (en `core/herramientas/mensajes.py`)
  manda de verdad por la API de Gmail (`sysint/gmail.py`, permiso
  `gmail.send`: sólo mandar, no leer) y **pide la contraseña** con el
  destinatario, el asunto y el texto a la vista. La dirección sale de la
  agenda de Cece, de los contactos de Google (People API: los guardados y
  los «otros contactos») o **del pedido del usuario** (`ajustar` lo guarda,
  también dictada: «arroba», «punto»): una dirección que no dijo y que no
  está en sus contactos no se usa. Con dos contactos del mismo nombre,
  pregunta. Con Gmail, «mandale/escribile un mail» es `mandar_mail`;
  `redactar_mail` queda para «dejame escrito», un borrador o el programa de
  correo. Sin internet o sin Gmail, todo como antes. **Los teléfonos de los
  contactos de Google** (misma People API, sin permiso nuevo): WhatsApp abre
  el chat de un contacto de Google si no está en la agenda de Cece, y
  `buscar_contacto` contesta «¿cuál es el número de…?» y «¿tengo a X en mis
  contactos?» (`ver_contactos` es sólo la agenda de Cece, y lo dice: con
  eso solo, el modelo local contestaba «no lo tenés»). Los nombres se
  comparan **por palabras, sin puntuación** (`palabras_de`): con `split()`,
  «Ro, Club de lectura» tenía «ro,» y «Ro» no lo encontraba. Si no hay
  palabra entera, comienzos («Gis») y errores de tipeo. `listar_contactos`
  lista o cuenta todos, con filtros (mail, teléfono, los dos…, nombre): hasta
  25 en la charla; más, **un .csv nuevo en Documentos** que se abre (al
  modelo le llega sólo la cantidad). Con Google reemplaza a `ver_contactos`.
  Ojo: `normalizar` convierte «mails» en «gmail»; los disparadores de mail
  usan `g?mails?`. `normalizar_telefono`
  entiende cómo se agenda en Argentina («011 15 …», «+54 9 …»). Con varios
  del mismo nombre, **la pregunta va armada** (`cual_de`): con «Preguntale a
  cuál», el modelo le hablaba a la persona («Preguntale a Ana si…»).
  **Agendar, cambiar y borrar contactos de Google** (28/09/2026): permiso
  `contacts` (antes `contacts.readonly`, que sigue leyendo hasta que se
  reconecte; sin él, `guardar_contacto` guarda en la agenda de Cece y avisa).
  Con Google, `guardar_contacto` agenda allá, **sin contraseña** (no pisa:
  si ya hay uno con ese nombre, manda a `modificar_contacto`);
  `modificar_contacto` (nombre, teléfono, mail; `sumar`, `quitar`) y
  `borrar_contacto` **piden la contraseña** con el antes y el después a la
  vista. Un teléfono o mail nuevo **tiene que estar en el pedido**
  (`telefono_dicho`, `dicha_en`). Los «otros contactos» no se editan (la
  API no deja): `Persona.recurso` vacío. Si está en la agenda de Cece y en
  Google, `borrar_contacto` pregunta de dónde (`de`). Lo que queda de un
  teléfono o mail conserva su tipo en Google (`_conservando`).
- **Mapas** (29/09/2026, fase 1 del plan de `PLAN.md`, modo A):
  `core/herramientas/mapas.py` (tema «mapas»: `donde_queda`, `como_llego`,
  `cuanto_tardo_ahora`, `datos_de_un_lugar`, `abrir_en_el_mapa`,
  `ver_lugares`, `guardar_lugar`, `borrar_lugar` con contraseña) sobre
  `sysint/osm.py`: Nominatim (buscar, con horario y teléfono en
  `extratags`) y las rutas de FOSSGIS (auto, a pie, bici; **sin tráfico**, y
  se dice). Sus reglas de uso: `User-Agent` con el enlace al proyecto, un
  pedido por segundo a Nominatim, lo consultado se guarda un día. El
  transporte público y el tráfico se abren en Google Maps en el navegador
  (sin clave). **Desde dónde**: el lugar que nombre el pedido, si no el
  predeterminado (Preferencias → Memoria → Lugares, tabla `lugares` de
  `memoria.sqlite3`; la estrella lo elige), y si no hay, se pregunta. Los
  horarios de OSM («Mo-Fr 09:00-20:00; PH off») los traduce
  `core/herramientas/horarios.py`; lo raro (meses, amanecer) no se adivina:
  se muestra tal cual. **Lo genérico y lo propio se buscan distinto**
  (`buscar_lugares`): «una farmacia», «el súper de a la vuelta»
  (`tipo_generico`) en radios de 700 m, 2 km y 10 km con hasta 50 resultados,
  y gana el más cercano (Nominatim no devuelve los más cercanos: con 5 en
  5 km daba una a 1,5 km habiendo una a 230 m); un nombre propio, primero en
  30 km y por relevancia, con lo que se llama igual adelante, después lo que
  tiene sus palabras, y lo que está a más de 100 km al final (`ordenar`); sin
  el artículo (`sin_articulo`). Sólo por cercanía, «el Obelisco» era la
  Terminal de Combis Obelisco; en todo el mundo, «museo de bellas artes» era
  el de Salta. **A Google Maps se le pasa la dirección escrita**
  (`Sitio.en_maps`), no el punto: con coordenadas elegía el comercio de ese
  punto o el número de al lado. `normalizar` lleva «cierra» a «cerrá»: los
  disparadores aceptan las dos (y `cerrar_aplicacion` excluye «¿a qué hora
  cierra…?»). **Fase 2**: cada pedido anota en `uso_de_mapas` qué faltó
  (horario, teléfono, tráfico, transporte), sin nombres ni direcciones; el
  resumen, en Preferencias → Memoria → Lugares. En la Ciudad, OSM tiene el
  horario del 15 % de los comercios y el teléfono del 11 %
  (`scripts/cobertura_osm.py`).
- `core/cerebro/voseo.py`: **de vos, aunque el modelo tutee**. Las formas de
  tuteo que no pueden ser otra cosa («tienes», «dime», «por ti») pasan a
  voseo antes de mostrar, leer y guardar, en los dos cerebros. `Voseador`
  retiene la palabra a medias de cada pedazo del modelo hasta que termina.
  Lo que también puede ser de tercera persona («revisa») no se toca. También
  saca los emojis (se leerían en voz alta por su nombre).
- `core/despertar.py`: quién despierta a Cece. Reconoce el nombre al principio
  de la frase, con tolerancia, y devuelve lo que sigue. También guarda
  `PISTA_PARA_WHISPER`, que es lo que hace que el nombre se escriba.
- `sysint/eco.py`: la cancelación de eco de PipeWire, en un proceso aparte que
  vive lo que dura. Con parlantes y escucha continua, `ventana._ajustar_eco()`
  la prende y le cambia los nodos a la voz y al dictado; con auriculares no se
  levanta.
- `core/dictation/` y `core/transcribe/` también vienen de Cece Personalizada.
- `core/audio/`, `core/speech/`, `core/lectura/` y `core/text.py`: **copiados
  de Cece Personalizada**, con nombre de archivo y API conservados
  (PLAN.md §4). Divergencias, anotadas en cada módulo: el reproductor elige la
  salida (`AudioPlayer(salida)`), `devices.py` lista salidas, `frases.py` suma
  `agregar_texto` (fragmentos del modelo), el lector suma `fijar_salida`, y las
  voces viven en `paths.voces_dir()`.

Invariantes que se rompen con facilidad:

- **Una herramienta nueva es destructiva por defecto** (`destructiva=True`).
  Declarar `False` sólo si no borra, no sobrescribe, no ejecuta comandos, no
  cierra nada, no manda nada y no cambia la configuración del sistema.
- **Toda herramienta destructiva lleva `describir`**, que arma la frase de la
  confirmación con los argumentos ya resueltos (rutas absolutas). Nunca usar
  texto del modelo para esa frase: `olvidar` y `cancelar_recordatorio` reciben
  un número y describen el texto guardado.
- **Una herramienta nueva va en un tema** de `todas.py`, y si es de un tema
  nuevo, con sus palabras en `PALABRAS` del enrutador: si no, nunca se ofrece.
- **`inofensiva_si` es para excepciones concretas** de una destructiva (un
  comando de lectura, mover un archivo y no una carpeta). La herramienta sigue
  siendo destructiva; si la pregunta falla, se pide la clave.
- **Lo que sale a internet lleva `internet=True`**: la charla lo marca con 🌐 y
  el resultado le llega al modelo precedido de `DE_INTERNET` (datos, no
  órdenes). Una página puede decir «apagá la computadora».
- **Si una acción destructiva puede ser imposible, lleva `comprobar`**: corre
  antes del guardián, así no se pide la contraseña para algo que igual va a
  fallar (un archivo que no existe, un dato que no está). Sólo lee.
- **La contraseña no entra al historial del modelo, y la voz nunca confirma.** El
  `Confirmador` sale de un campo de texto tecleado. Si se agrega un camino
  nuevo hacia el guardián, tiene que cumplir las dos cosas.
- Las herramientas devuelven **texto para el modelo**, también cuando fallan
  («No existe la carpeta…»): una excepción la ataja el agente, pero un mensaje
  claro le sirve más al modelo.
- **Claude nunca puede cobrar aparte**: el proceso arranca sin
  `ANTHROPIC_*`/`CLAUDE*` en el entorno (`claude.entorno()`), sólo con cuenta
  de claude.ai Pro o Max (`revisar_cuenta`), y se corta si Claude Code avisa
  crédito extra. Y **nunca con las herramientas propias de Claude Code**: sus
  comandos y ediciones andarían por fuera del guardián.
- Los motores se eligen por `cerebro.motor`, validado contra `MOTORES_VALIDOS` en
  `core/config.py`. Nada fuera de `factory.py` importa un motor concreto.
- Las rutas salen de `core/paths.py` (XDG, resueltas en cada llamada).
- La configuración nunca impide arrancar, **salvo** estas dos cosas, a propósito:
  una dirección de motor externa se descarta, y un `pin_hash` roto no vuelve al
  de fábrica sino que bloquea lo destructivo.

## Trampas encontradas

- **Un `Adw.ComboRow` con `use_subtitle` sólo muestra el valor si la lista le
  llega con el subtítulo ya prendido**: con la primera opción elegida, el
  subtítulo quedaba vacío. `_valor_como_subtitulo` le vuelve a poner la lista
  (antes de conectar «notify::selected», que cambia al medio).
- **La ventana verificaba la contraseña de cuando se abrió** (`config`, no
  `self._config`): cambiarla desde Preferencias no habría valido hasta
  reiniciar. Lo que se cambia en vivo se lee de `self._config`.
- **`Adw.PreferencesDialog` con búsqueda tiene una página más, sin título**
  (la de resultados): las pruebas que cuentan páginas la saltean.
- **Llamarla con la ventana cerrada tiene que mostrarla.** El dictado sólo le
  pasaba el pedido a la charla, y Cece contestaba escondida. `al_despertar`
  la muestra; con «Cece» sola, `al_no_pidieron_nada` la devuelve a como
  estaba (`close()` como la X, o `minimize()`) si nadie pidió nada ni empezó a
  escribir. **Minimizada, `present()` no alcanza en Wayland** (una aplicación
  no puede desminimizarse; queda suspendida): `traer_al_frente()` la esconde y
  la vuelve a mostrar. Lo usan el despertar, la contraseña y Super+C.
- **En libadwaita, la barra de abajo de un `ToolbarView` también es una barra
  de título**: con doble clic maximizaba. **`gtk-titlebar-double-click` no
  sirve en Wayland**: GTK 4.10+ le pasa el gesto a GNOME
  (`Gdk.Toplevel.titlebar_gesture`), que usa su configuración, la de todas las
  ventanas (se probó y el usuario lo vio seguir pasando). Cada barra atrapa el
  segundo clic en la fase de captura, salvo sobre botones y campos
  (`ui/barras.py`). **En un diálogo, la hoja entera es un asa**
  (`WindowHandle < AdwFloatingSheet`), además de sus barras: la ventana, con
  cada diálogo que se abre (`notify::visible-dialog`), pone el bloqueo en el
  padre de cada `Gtk.WindowHandle` (`atrapar_en_asas`). Lo mismo en la
  ventana misma: **el asa es más grande que la barra** (el margen alrededor
  de la caja de escribir maximizaba con el bloqueo puesto sólo en la barra).
  Un bloqueo en la ventana entera que mirara si el clic caía en un asa no
  anduvo. **Y la caja de escribir vacía deja pasar el doble clic** hasta el
  asa: el bloqueo de captura la excluye (para seleccionar palabras), así que
  hay otro en la fase de burbuja, en el hijo de cada asa, que atrapa lo que
  la caja no usó. Confirmado con `prueba_doble_clic.py`: sin él, la caja
  vacía restauraba la ventana; con él, no, y el doble clic sigue
  seleccionando la palabra.
- **Claude Code desde un programa** (`claude -p`, 24/09/2026): arrancarlo
  cuesta ~2 s, por eso queda abierto con `--input-format stream-json`. Sin
  `--setting-sources ""` cargaría los hooks, MCP y ajustes del usuario; sin
  `--no-session-persistence`, cada charla de Cece quedaría en el historial de
  Claude Code. Con `--system-prompt` igual agrega el mail de la cuenta, la
  carpeta y el sistema. Cada turno trae un `rate_limit_event` con lo usado
  del plan (ventana de 5 horas y semanal). Las variables `CLAUDE*` de un
  Claude Code que esté corriendo a Cece se quitan por las dudas (no se vio
  que molestaran).

- **El usuario escribe en tuteo, en voseo y con errores de tipeo.** Las
  palabras del enrutador y los disparadores estaban sólo en voseo («cerrá»), y
  «cierra Spotify», «manda un whastapp» y «manda un Gmail» terminaron como
  recordatorios: el modelo no recibió la herramienta y agarró la parecida.
  `core/cerebro/normalizar.py` lleva el pedido a voseo y corrige el vocabulario
  antes de reconocerlo. Escribir las palabras nuevas en voseo alcanza.
- **El modelo inventa datos que no le dieron**: un número de teléfono para
  «Lucía» en un WhatsApp. Un parámetro que el usuario casi nunca dice y
  que, inventado, hace daño, mejor no ofrecerlo (`redactar_whatsapp` ya no
  tiene teléfono).
- **Y dice que hizo lo que no hizo**: «lo mandé por ti» de un mail que sólo
  quedó escrito. El resultado de la herramienta tiene que decirlo sin lugar a
  dudas («Todavía NO se mandó»).
- **«Ya está abierto» suena a «ya lo estaba»**: el resultado de abrir le dice
  al modelo cómo contarlo.
- **Una página con Cloudflare «challenge» no se puede leer** (pide ejecutar
  JavaScript en un navegador, a propósito): no se saltea; se explica y se
  ofrece abrirla en el navegador.
- **Un disparador demasiado amplio hace insistir con la herramienta
  equivocada**: «poné la siguiente canción» disparaba `buscar_en_spotify`, el
  agente le insistía y el modelo preguntaba «¿cuál canción?».

- **La búsqueda de DuckDuckGo (versión HTML) pide POST**: por GET devuelve su
  página de inicio, sin resultados y sin error. `web.bajar(formulario=…)`.
- **`capture_output` junta toda la salida en memoria antes de recortarla**: un
  `cat /dev/urandom` la llenaría en los 60 s de espera. La terminal lee con un
  tope y mata el grupo de procesos al llegar (`_correr_con_tope`).
- **El brillo se cambia por logind** (`Session.SetBrightness`), que se lo deja
  a la sesión activa sin root; `/sys/class/backlight` es sólo de lectura.
- **El portapapeles puede no tener texto** (una captura copiada es
  `image/png`): se miran los tipos con `wl-paste --list-types` antes de leer.

- **Con la cancelación de eco andando, elegir otra salida o micrófono no hacía
  nada**: el cancelador quedaba apuntando a los de cuando se prendió, y Cece
  seguía hablando y escuchando por ahí. Ahora recuerda sus `destinos` y
  `_ajustar_eco` lo rearma si cambian. Y `por_auriculares` mira la salida
  elegida en Preferencias, no la del cancelador (que nunca parece de
  auriculares). Parecía que «no detectaba» lo conectado con Cece abierta.
- **Las listas de salidas y micrófonos salen de `pw-dump`** (`pipewire.dispositivos`),
  lo de ese instante; el monitor de GStreamer queda para avisar cambios y
  como respaldo. Preferencias las revisa cada 2 s mientras está abierta, y no
  ofrece los nodos del cancelador (`ce-ce-…`).
- **`pgrep -f` y `pkill -f` se encuentran a sí mismos** si el patrón está en la
  misma línea de comando que los lanza: un «esperar mientras corra X» con
  `pgrep -f X` no termina nunca (quedó uno colgado un día entero), y un
  `pkill -f X` mata al propio shell (pasó dos veces). Usar el PID, o el truco
  del corchete: `pgrep -f "[p]rueba_ventana.py"`.

- **Para probar la instalación sin tocar la del usuario**: `HOME` y las `XDG_*`
  a una carpeta temporal, `UV_CACHE_DIR` y `UV_PYTHON_INSTALL_DIR` a los reales
  (si no, uv baja todo de nuevo) y **`GSETTINGS_BACKEND=memory`**: los atajos
  de GNOME no viven en `HOME` sino en dconf, y `--instalar` le cambiaría Super+C
  de verdad a la instalación de prueba. `REGISTRO.md` (23/09) tiene la receta.
- **Un venv no se puede mover**: guarda rutas absolutas (`pyvenv.cfg`, los
  scripts). Por eso cada versión se arma en su carpeta final y lo que cambia
  es un enlace, en vez de armarla aparte y renombrarla.

- **Con la escucha continua, la voz quedaba en pausa para siempre.** La
  ventana pausa la voz mientras escucha (apretando para hablar, se oiría a sí
  misma), y en escucha continua el micrófono no se cierra nunca: Cece no decía
  nada. En continua habla, y la protegen la cancelación de eco o los
  auriculares; con parlantes y sin cancelación, no se deja cortar hablándole
  encima (se cortaría sola).
- **Las notificaciones van por `org.freedesktop.Notifications`, no por
  `Gio.Notification`.** La de GIO le deja a GNOME resolver la aplicación por
  su `.desktop`, y Ce.Ce sin empaquetar no tiene uno instalado: para no
  depender de eso se habla directo con el servicio de notificaciones
  (`sysint/notificaciones.py`). No se comprobó que la de GIO falle; se eligió
  el camino que no lo necesita. Al empaquetar (Fase 7) se puede revisar.
- **Con la ventana escondida, `active_window` puede no devolverla**: la app la
  busca en `get_windows()` (`Aplicacion._ventana`).

- **`/sys/class/power_supply` no son sólo el cargador y la batería.** Los
  puertos USB-C aparecen ahí, y uno vacío dice «Discharging» para siempre:
  buscar esa palabra en cualquier fuente daba «a batería» con la máquina
  enchufada, y la escucha continua no arrancaba nunca. Manda el cargador
  (`type=Mains` con `online=1`); la batería sólo se mira si no hay ninguno.
- **Un aviso puede llegar antes de que exista dónde mostrarlo.** El dictado
  avisa desde el constructor de `ControlDeDictado`, que corre dentro del de la
  ventana: `_avisar` los guarda hasta que `_armar()` termina, y lo que enciende
  la escucha continua al arrancar espera un `GLib.idle_add`. Antes, un aviso
  temprano dejaba a Ce.Ce sin abrir, con un `AttributeError: _avisos`.
- **Whisper no escribe «Cece» si no se le avisa que existe.** Escribía «sese»,
  «César» o «sí, sí», y la escucha continua despertaba el 69 % de las veces.
  Con `initial_prompt` (`PISTA_PARA_WHISPER`) pasa a 94 % y a cero despertares
  de más. Medido con `scripts/medir_despertar.py`, y medido también que no
  ensucia el dictado normal antes de dejarla puesta siempre.
- **La comparación tolerante con palabras de tres letras despierta cualquier
  cosa**: «ese» se parece un 86 % a «cese». Por debajo de cuatro letras sólo
  vale la igualdad.
- **La cancelación de eco quita sólo lo que sale por su propio nodo.** Lo que
  se reproduce directo en los parlantes (otra aplicación, otra persona) pasa
  entero por el micrófono limpio: por eso se la puede seguir interrumpiendo.
  Sus nodos tardan un instante en aparecer, así que `encender()` espera a
  verlos en `pw-dump` antes de devolver: hablar por un nodo que todavía no
  existe suena por la salida predeterminada (ver la trampa de `pipewiresink`).

- **`Aplicacion.do_activate` corre aunque la prueba tenga su propio
  «activate»**: abría una ventana de verdad, con dictado de verdad, que en la
  caché temporal de la prueba bajaba Whisper de Hugging Face (146 MB por
  corrida). `prueba_ventana.py` usa `AplicacionDePrueba`, sin ventana propia.
  Si aparece «unauthenticated requests to the HF Hub» en una prueba, algo está
  saliendo a internet: buscarlo.
- **faster-whisper consulta a Hugging Face en cada carga**, aunque tenga el
  modelo en disco («You are sending unauthenticated requests to the HF
  Hub»). Se carga con `local_files_only` cuando el modelo está: privado y sin
  internet. Los modelos van en la caché de Ce.Ce (`~/.cache/ce-ce/models`),
  con copia propia de `base`. Ojo al probar: si una prueba redirige
  `XDG_CACHE_HOME`, el modelo no está ahí y se baja entero (pasó: 742 MB en
  `/tmp`, ya borrados).
- **El portal de atajos globales no sirve para Ce.Ce sin empaquetar.** GNOME
  sólo se lo da a una aplicación abierta desde el menú de aplicaciones; abierta
  desde una terminal, lo rechaza sin mostrar nada, ni siquiera presentándose
  con el app-id. Super+C es un atajo propio de GNOME: `ce-ce --instalar-atajo`
  (sin tocar los otros atajos; se quita con `--quitar-atajo`).
- **La captura del micrófono entrega float32 entre -1 y 1**, no enteros: la
  barra de prueba de las preferencias lo volvía a dividir por 32768 y se
  quedaba siempre en cero.
- **El micrófono de unos auriculares con cable es un puerto de «Audio
  Interno»**, igual que la salida: no aparece aparte. Se muestra el puerto
  activo («· Micrófono interno»).

- **En esta notebook, parlantes y auriculares con cable son UNA salida**
  («Audio Interno», `alsa_output.pci-0000_00_1f.3.analog-stereo`) con dos
  puertos. Al enchufar los auriculares, el sistema pasa todo el sonido a ellos:
  una aplicación no puede separarlos. El chip (Realtek ALC3204) tiene dos
  salidas por dentro, pero el sistema lo presenta como un solo dispositivo;
  separarlas exigiría tocar el controlador (sudo y reinicio), no se hizo.
  Separados de verdad sólo andan auriculares Bluetooth o USB. Ce.Ce muestra el
  puerto activo («Audio Interno · Auriculares», `sysint/pipewire.py`, desde
  `pw-dump`) y lo explica en las preferencias. Enchufar no agrega ni quita
  un dispositivo: el monitor avisa con `DEVICE_CHANGED`.
- **`pipewiresink` con una salida que no existe no falla: suena por la
  predeterminada.** Por eso `VozDeCece` pregunta si la salida está antes de
  hablar, y calla si no. Se comprobó por las malas: una salida de prueba que
  no llegó a crearse hizo sonar la frase por los parlantes. Para probar la
  salida sin ruido, una salida muda que persista:
  `pw-cli create-node adapter '{ factory.name=support.null-audio-sink
  node.name=ce-ce-prueba-muda media.class=Audio/Sink object.linger=true }'`,
  mirar con `pw-link -l`, y `pw-cli destroy <id>` al terminar.
- **A la voz se le avisa en el hilo de la charla, no en el de la interfaz**
  (`_OyenteGtk`): encolar una frase no toca widgets, y así la primera suena
  antes.
- **Con la pantalla bloqueada, GNOME no dibuja las ventanas** y GTK no las
  acomoda: `prueba_ventana.py` falla con «la ventana no se está dibujando».
  No es el código; se ve con
  `gdbus call --session --dest org.gnome.ScreenSaver --object-path /org/gnome/ScreenSaver --method org.gnome.ScreenSaver.GetActive`.
- **El modelo escribe en fragmentos cortados en cualquier lado.** `agregar_texto`
  sólo corta en un final de frase seguido de espacio: si no, «3.5» y
  «notas.txt» se partían mientras llegaban.

- **Lo decidido en un diálogo de libadwaita se hace un instante después de
  «response», con `GLib.idle_add`** (`_al_cerrarse` en `ui/charlas.py`). Dos
  razones: con un diálogo abierto la ventana no atiende el cierre (también
  está en el CLAUDE.md de Cece Personalizada), y **con un clic real el diálogo
  emite «closed» antes que «response»**: una versión que esperaba a «closed»
  no sabía qué se había tocado, y ningún botón andaba. **Las pruebas tocan el
  botón** (`responder()` en `prueba_ventana.py`, que emite «clicked»): emitir
  «response» a mano sigue el orden inverso y la hacía pasar igual.
- **`Adw.ToolbarView` no se puede heredar** («could not create new GType»): el
  panel es una `Gtk.Box` que la contiene.
- **El `Viewport` de un `ScrolledWindow` sigue al foco**, y en la charla eso no
  sirve: se apaga (`set_scroll_to_focus(False)`) y la ventana baja sola hasta
  la tarjeta de la contraseña cuando aparece.
- **Salir con Ctrl+Q tiene que cerrar la ventana**, no terminar la aplicación
  (`app.quit()` se saltea la pregunta de guardar).

- **Con barra vertical automática, un `Gtk.ScrolledWindow` nunca mide menos de
  ~54 px**: lo impone la barra, y se le quita con CSS (`min-height: 0` en
  `scrollbar`, `trough` y `slider`, en `ui/estilo.py`). Su alto natural tampoco
  sigue al del texto, así que el alto de la caja para escribir lo fija
  `min_content_height`, medido (`_ajustar_alto_del_texto`). **No apagar la barra
  para que crezca sola**: se probó, y al pegar un texto largo la caja saltaba
  por un instante al alto completo antes de volver al tope. Y en GTK4 no existe
  `set_vscrollbar_policy`: es `set_policy(h, v)`; llamarlo falla dentro de un
  manejador de señal y no se nota.
- **La lista de tareas de la tarjeta mide lo que ocupan las primeras 10**
  (`_ListaDeAcciones`, en cada cuadro): un tope fijo de 260 px dejaba ver 4
  o 5, porque cada tarea se parte en dos o tres renglones. Tres cosas que
  aparecieron: un `ScrolledWindow` con sólo `max_content_height` recibía
  menos (GTK la medía como si los renglones no se partieran), así que también
  lleva `min_content_height`; **un `Gtk.FlowBox` se mide en una fila y ocupa
  dos**, y la charla no dejaba bajar hasta los botones (ahora es una grilla
  fija); y **mover la charla dentro de «changed» del ajuste no la mueve**
  (llega mientras GTK acomoda): `_al_crecer` lo repite un instante después,
  con `queue_allocate`. Si la ventana es tan baja que no entran 10, la lista
  se achica para que la tarjeta entre entera.
- **El alto de un `Gtk.TextView` recién cambiado es el de antes**: acomoda las
  líneas en segundo plano. Se mide a los 30 ms y otra vez a los 300 ms (con la
  máquina ocupada tarda más), y la caja vacía no se mide: un control que llegue
  tarde mediría el texto que ya no está.
- **A batería, el modelo escribe tres veces más lento** (la CPU baja a ~1 GHz):
  5,5 tokens/s contra ~15 enchufada. Antes de comparar latencias entre
  corridas, mirar `cat /sys/class/power_supply/*/status`.
- **Las pruebas de la ventana no son confiables con Ollama trabajando**: con
  la CPU saturada, GTK tarda segundos en acomodar la ventana y las esperas se
  vencen. No correrlas a la vez que una evaluación.
- **El prompt decide si el modelo actúa.** Prohibirle decir «voy a hacerlo»
  logró lo contrario (abrir la calculadora pasó de 3/4 a 0/4); «primero actuás
  y después contás» lo resolvió (12/12). Y como el prompt no alcanza siempre,
  `agente.promete()` detecta la promesa sin acción y le insiste una vez. Todo
  cambio al prompt se mide con `scripts/evaluar_modelos.py` antes de dejarlo.
- **El modelo le cree más a su memoria que a la carpeta.** Por eso los
  resultados de pedidos anteriores le llegan marcados como viejos
  (`RESULTADO_VIEJO`), y por eso cada herramienta tiene `disparadores`: si se
  la pidió directo y no la llamó, el agente le insiste. Una herramienta nueva
  que haga algo pedible («mové», «renombrá») tiene que declarar los suyos.
- **Con Ce.Ce abierto, una prueba que arranque otra `Aplicacion` no abre nada**:
  la aplicación es única y le pasa el control a la ventana que ya está. Las
  pruebas usan `Aplicacion(unica=False)`. Y si esa ventana está charlando, las
  pruebas con el modelo real esperan su turno: Ollama atiende de a un pedido.
- **Una acción autorizada puede fallar igual** (`gio trash` no mueve entre
  discos). El agente lo avisa con `error=` en `al_usar_herramienta`, y la
  transcripción la muestra como no hecha, con el motivo.
- **`gio trash` respeta `XDG_DATA_HOME`**: en una prueba con carpetas XDG
  temporales, la papelera es otra; y si esa carpeta está en otro disco que el
  archivo, falla con «entre sistemas de archivos».

- **`qwen3:4b` en Ollama ya no es el modelo híbrido**: desde la versión 2507 es
  la variante que razona siempre. Ignora `think: false` y, como su plantilla no
  abre `<think>`, Ollama no separa el razonamiento: llega en inglés, mezclado
  con el contenido, hasta un `</think>` suelto. Pasó en la primera prueba real.
  `ollama.py` lo filtra (`quitar_razonamiento`, `FiltroDeRazonamiento`), pero la
  solución es usar un modelo que no razone. Para el Qwen3 de 4B, eso es
  `qwen3:4b-instruct`.
- **`getpass` no muestra nada, y el teclado numérico con Bloq Num apagado manda
  flechas.** En la primera prueba eso se leyó como «no me deja escribir», y las
  secuencias invisibles (`ESC [ B`…) llegaban como una contraseña incorrecta.
  `sysint/secreto.py` muestra un «•» por dígito, descarta las secuencias de
  escape y avisa de Bloq Num.
- El prompt con las herramientas ocupa ~700 tokens. Leerlo en CPU cuesta ~5 s la
  primera vez; Ollama cachea el prefijo y después son décimas. Por eso el
  `keep_alive` de 30 minutos y el `num_ctx` fijo (`cerebro.contexto`): si
  cambia el contexto, el modelo se recarga.
- Ubuntu no traduce los `.desktop` con `Name[es]`: los deja en inglés y los
  traduce por gettext con el dominio de `X-Ubuntu-Gettext-Domain`, desde
  `/usr/share/locale-langpack`. Por eso `escritorio.py` guarda como alias el
  nombre traducido, el original y el id («Configuración» = «Settings»).
- `str.isdigit()` acepta «²» y dígitos de otros alfabetos: el PIN se valida
  contra `0123456789`.
- `configparser` pasa las claves a minúsculas. `entrada.get("Name[es]")` anda
  porque la búsqueda también se hace en minúsculas.
