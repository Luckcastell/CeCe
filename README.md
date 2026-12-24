# CeCe

Asistente personal de escritorio para Ubuntu/GNOME, desarrollado en Python. Permite interactuar mediante texto y voz con un modelo de inteligencia artificial y utilizar herramientas del sistema desde una interfaz gráfica o una consola.

## Funcionalidades

- Conversación con modelos locales mediante Ollama y opción de integración con Claude a través de Claude Code.
- Dictado de voz con faster-whisper y síntesis de voz con Piper.
- Gestión de conversaciones, historial, memoria y recordatorios.
- Herramientas para consultar información del equipo, abrir aplicaciones, buscar y leer archivos de texto y planillas, y gestionar archivos.
- Herramientas de integración con servicios externos, como correo electrónico, calendarios y almacenamiento en la nube, sujetas a configuración y autorización.
- Confirmación mediante contraseña para acciones sensibles, según el tipo de herramienta.
- Integración con GNOME, incluyendo notificaciones y acceso mediante atajos de teclado.

## Tecnologías

| Área | Tecnologías |
| --- | --- |
| Lenguaje | Python 3.12–3.13 |
| Interfaz | GTK 4, libadwaita y PyGObject |
| IA | Ollama, modelos locales y Claude Code (opcional) |
| Audio | faster-whisper, Piper TTS y PipeWire |
| Desarrollo y calidad | uv, pytest, Ruff y mypy |

## Arquitectura

```text
ce_ce/
├── core/        # Agente, conversación, herramientas, audio y seguridad
├── sysint/      # Integraciones con el sistema operativo y servicios
├── ui/          # Componentes de la interfaz gráfica
├── app.py       # Aplicación de escritorio
└── __main__.py  # Punto de entrada y modo consola
tests/           # Pruebas automatizadas
scripts/         # Herramientas de evaluación y medición
evaluaciones/    # Registros de pruebas experimentales
```

El núcleo se mantiene separado de GTK. El agente selecciona herramientas registradas y utiliza una capa de autorización para las operaciones sensibles. La interfaz coordina las conversaciones, la configuración y la interacción por voz.

## Ejecución en desarrollo

Requiere Ubuntu/GNOME, Python compatible gestionado con uv, las dependencias de escritorio y audio correspondientes, y Ollama instalado y en ejecución. Las funciones de audio requieren modelos y dispositivos compatibles; las integraciones externas se configuran por separado.

```bash
git clone https://github.com/Luckcastell/CeCe.git
cd CeCe
uv sync
ollama pull qwen3:4b-instruct
uv run ce-ce
```

Para utilizar la interfaz de consola:

```bash
uv run ce-ce --consola
```

El modelo indicado es el predeterminado en esta versión. Su disponibilidad y rendimiento dependen del equipo. Las instrucciones detalladas del entorno están en [AGENTS.md](AGENTS.md).

## Pruebas y calidad

```bash
uv run pytest
uv run ruff check .
uv run mypy
```

El repositorio incluye pruebas unitarias y de integración, así como scripts para evaluar modelos, dictado, audio y rendimiento. Las pruebas que necesitan un modelo activo o hardware de audio se excluyen de la ejecución predeterminada de pytest.

## Estado

Proyecto personal experimental (versión 0.1.0), desarrollado mediante prototipos, pruebas y mejoras iterativas. No es un producto comercial ni una distribución estable. La disponibilidad de integraciones depende de las credenciales, permisos y servicios externos configurados por cada usuario.

El proyecto surgió de dos prototipos de aprendizaje sobre herramientas de Linux y una terminal con funciones personalizadas. Es independiente del asistente Suriel, enfocado en consultas sobre documentos.
