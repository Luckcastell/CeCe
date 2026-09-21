# CLAUDE.md

Guía para Claude Code (claude.ai/code) al trabajar en este repositorio.

**Ce.Ce** es un asistente personal al estilo «JARVIS» para Ubuntu/GNOME, que se
llama **Cece**. Se le habla o se le escribe, piensa con un modelo **local**
(Ollama) y actúa sobre la computadora con herramientas. Toda acción destructiva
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
uv run ce-ce                                 # charla por consola (Fase 1)
uv run ce-ce --cambiar-pin                   # cambiar la contraseña de las acciones destructivas
uv run pytest                                # tests sin modelo ni hardware
uv run pytest -m modelo                      # los que hablan con Ollama de verdad
uv run ruff check . && uv run ruff format .  # lint y formato
uv run mypy                                  # tipos (strict en core/ y sysint/)
uv run python scripts/evaluar_modelos.py <modelo>…   # comparar modelos (ver evaluaciones/)
```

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
  trae las de fábrica. Lo que toca el sistema va en `sysint/escritorio.py`.
- `core/seguridad/`: `pin.py` (hash scrypt) y `guardian.py` (la confirmación).
- `core/conversacion.py`: la transcripción que va a mostrar la ventana, con el
  origen (escrito o voz) de cada mensaje.

Invariantes que se rompen con facilidad:

- **Una herramienta nueva es destructiva por defecto** (`destructiva=True`).
  Declarar `False` sólo si no borra, no sobrescribe, no ejecuta comandos, no
  cierra nada, no manda nada y no cambia la configuración del sistema.
- **Toda herramienta destructiva lleva `describir`**, que arma la frase de la
  confirmación con los argumentos ya resueltos (rutas absolutas). Nunca usar
  texto del modelo para esa frase.
- **La contraseña no entra al historial del modelo, y la voz nunca confirma.** El
  `Confirmador` sale de un campo de texto tecleado. Si se agrega un camino
  nuevo hacia el guardián, tiene que cumplir las dos cosas.
- Las herramientas devuelven **texto para el modelo**, también cuando fallan
  («No existe la carpeta…»): una excepción la ataja el agente, pero un mensaje
  claro le sirve más al modelo.
- Los motores se eligen por `cerebro.motor`, validado contra `MOTORES_VALIDOS` en
  `core/config.py`. Nada fuera de `factory.py` importa un motor concreto.
- Las rutas salen de `core/paths.py` (XDG, resueltas en cada llamada).
- La configuración nunca impide arrancar, **salvo** estas dos cosas, a propósito:
  una dirección de motor externa se descarta, y un `pin_hash` roto no vuelve al
  de fábrica sino que bloquea lo destructivo.

## Trampas encontradas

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
