"""Motor de transcripción basado en faster-whisper (CTranslate2).

Se importa de forma perezosa, igual que GStreamer en `core/audio/gst.py`: el
resto del core debe poder usarse sin tener el motor instalado.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from ce_ce.core import paths
from ce_ce.core.transcribe.engine import (
    CancelCheck,
    ProgressCallback,
    TranscriptionCancelled,
    TranscriptionEngine,
    TranscriptionError,
)
from ce_ce.core.transcribe.models import Segment, Transcription, TranscriptionOptions

log = logging.getLogger(__name__)

# Tamaño aproximado de cada modelo en disco, para poder avisar antes de bajarlo.
MODEL_SIZES_MB: dict[str, int] = {
    "tiny": 75,
    "base": 145,
    "small": 484,
    "medium": 1530,
    "large-v3": 3090,
    "turbo": 1620,
}

# Combinaciones válidas de dispositivo y precisión. En CPU no existe float16.
_CPU_COMPUTE_FALLBACK = {"int8_float16": "int8", "float16": "float32"}


def _import_faster_whisper() -> Any:
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise TranscriptionError(
            "Falta faster-whisper. Instalalo con: uv add faster-whisper"
        ) from exc
    return WhisperModel


class FasterWhisperEngine(TranscriptionEngine):
    """Mantiene un modelo cargado entre transcripciones.

    Cargar el modelo cuesta segundos, así que se conserva y solo se recrea si
    cambian el modelo, el dispositivo o la precisión.
    """

    def __init__(self) -> None:
        self._model: Any = None
        self._loaded_key: tuple[str, str, str] | None = None
        self._active_device = ""

    @property
    def active_device(self) -> str:
        return self._active_device

    # ---- carga del modelo ------------------------------------------------

    def _resolve_device(self, options: TranscriptionOptions) -> tuple[str, str]:
        """Decide dispositivo y precisión efectivos.

        «auto» prueba la GPU y cae a CPU si CTranslate2 no la encuentra, que es
        lo que pasa cuando faltan las bibliotecas CUDA.
        """
        device = options.device.strip().lower() or "auto"
        compute_type = options.compute_type

        if device in ("auto", "cuda") and _cuda_available():
            return "cuda", compute_type

        if device == "cuda":
            log.warning("Se pidió CUDA pero no está disponible; se usa la CPU.")

        return "cpu", _CPU_COMPUTE_FALLBACK.get(compute_type, compute_type)

    def _ensure_model(self, options: TranscriptionOptions) -> Any:
        device, compute_type = self._resolve_device(options)
        key = (options.model, device, compute_type)

        if self._model is not None and self._loaded_key == key:
            return self._model

        whisper_model = _import_faster_whisper()
        log.info("Cargando modelo %s en %s (%s)", options.model, device, compute_type)

        try:
            model = whisper_model(
                options.model,
                device=device,
                compute_type=compute_type,
                download_root=str(paths.models_dir()),
                cpu_threads=options.cpu_threads,
                # Con el modelo en disco, no se consulta a Hugging Face: sin esto
                # cada carga le preguntaba por internet si había una versión
                # nueva (propio de Ce.Ce: privado e independiente).
                local_files_only=self.is_model_ready(options),
            )
        except Exception as exc:
            if device == "cuda":
                # Quedarse sin VRAM es esperable en una GPU pequeña: se reintenta
                # en CPU en vez de dejar a la persona sin transcripción.
                log.warning("Falló la carga en GPU (%s); se reintenta en CPU.", exc)
                return self._load_on_cpu(options, whisper_model)
            raise TranscriptionError(_explain_load_failure(exc, options)) from exc

        self._model = model
        self._loaded_key = key
        self._active_device = device
        return model

    def _load_on_cpu(self, options: TranscriptionOptions, whisper_model: Any) -> Any:
        compute_type = _CPU_COMPUTE_FALLBACK.get(options.compute_type, options.compute_type)
        try:
            model = whisper_model(
                options.model,
                device="cpu",
                compute_type=compute_type,
                download_root=str(paths.models_dir()),
                cpu_threads=options.cpu_threads,
                # Con el modelo en disco, no se consulta a Hugging Face: sin esto
                # cada carga le preguntaba por internet si había una versión
                # nueva (propio de Ce.Ce: privado e independiente).
                local_files_only=self.is_model_ready(options),
            )
        except Exception as exc:
            raise TranscriptionError(_explain_load_failure(exc, options)) from exc

        self._model = model
        self._loaded_key = (options.model, "cpu", compute_type)
        self._active_device = "cpu"
        return model

    def precargar(self, options: TranscriptionOptions) -> None:
        self._ensure_model(options)

    def is_model_ready(self, options: TranscriptionOptions) -> bool:
        """True si el modelo ya está descargado: evita una espera sorpresa."""
        directory = paths.models_dir()
        if not directory.exists():
            return False
        # faster-whisper guarda cada modelo en una carpeta con su nombre dentro
        # del download_root; basta con que exista un archivo de pesos.
        patron = f"*{options.model}*"
        return any(
            candidato.is_dir() and any(candidato.rglob("*.bin"))
            for candidato in directory.glob(patron)
        ) or any(directory.rglob(f"*{options.model}*/model.bin"))

    def unload(self) -> None:
        self._model = None
        self._loaded_key = None
        self._active_device = ""

    # ---- transcripción ---------------------------------------------------

    def transcribe(
        self,
        audio_path: Path,
        options: TranscriptionOptions,
        on_progress: ProgressCallback | None = None,
        should_cancel: CancelCheck | None = None,
    ) -> Transcription:
        if not audio_path.exists():
            raise TranscriptionError(f"No se encontró el archivo de audio {audio_path}.")

        model = self._ensure_model(options)

        try:
            segment_iter, info = model.transcribe(
                str(audio_path),
                language=options.language or None,
                beam_size=options.beam_size,
                initial_prompt=options.initial_prompt or None,
                vad_filter=True,
            )
        except Exception as exc:
            raise TranscriptionError(f"No se pudo transcribir {audio_path.name}: {exc}") from exc

        total = float(getattr(info, "duration", 0.0) or 0.0)
        segments: list[Segment] = []

        # El trabajo real ocurre al iterar. Whisper procesa el audio en ventanas
        # de 30 s y entrega de golpe todos los segmentos de cada ventana, así que
        # el avance y la cancelación tienen esa granularidad: no son inmediatos.
        try:
            for raw in segment_iter:
                if should_cancel is not None and should_cancel():
                    raise TranscriptionCancelled("Transcripción cancelada.")
                segments.append(
                    Segment(start=float(raw.start), end=float(raw.end), text=raw.text.strip())
                )
                if on_progress is not None and total > 0:
                    on_progress(min(1.0, float(raw.end) / total))
        except TranscriptionCancelled:
            raise
        except Exception as exc:
            if self._active_device == "cuda" and _is_cuda_runtime_failure(exc):
                # El fallo aparece recién al inferir, no al cargar: se rehace en
                # CPU en vez de dejar a la persona sin transcripción.
                log.warning("La GPU falló durante la transcripción (%s); se reintenta en CPU.", exc)
                self.unload()
                return self.transcribe(
                    audio_path,
                    TranscriptionOptions(
                        model=options.model,
                        device="cpu",
                        compute_type=options.compute_type,
                        language=options.language,
                        beam_size=options.beam_size,
                        cpu_threads=options.cpu_threads,
                        initial_prompt=options.initial_prompt,
                    ),
                    on_progress,
                    should_cancel,
                )
            raise TranscriptionError(f"Falló la transcripción de {audio_path.name}: {exc}") from exc

        if on_progress is not None:
            on_progress(1.0)

        return Transcription(
            segments=segments,
            language=str(getattr(info, "language", "") or options.language),
            model=options.model,
            duration_ms=int(total * 1000),
            source_path=str(audio_path),
        )


# CTranslate2 carga estas bibliotecas en la primera inferencia, no al construir
# el modelo. Si faltan, la GPU parece disponible y el fallo llega mucho después.
_CUDA_LIBRARIES = ("cublas", "cudnn")


def _cuda_available() -> bool:
    """True si hay GPU **y** las bibliotecas CUDA que CTranslate2 necesita.

    Comprobar solo `get_cuda_device_count()` no basta: con el driver de NVIDIA
    instalado pero sin cuBLAS ni cuDNN, devuelve una GPU, el modelo carga sin
    quejarse y la transcripción muere al primer segmento con
    «Library libcublas.so.12 is not found».
    """
    try:
        import ctranslate2

        if int(ctranslate2.get_cuda_device_count()) <= 0:
            return False
    except Exception as exc:
        log.debug("CUDA no disponible: %s", exc)
        return False

    import ctypes.util

    faltantes = [lib for lib in _CUDA_LIBRARIES if ctypes.util.find_library(lib) is None]
    if faltantes:
        log.info(
            "Hay GPU pero faltan las bibliotecas %s; se transcribe en CPU. "
            "Para usar la GPU: uv add nvidia-cublas-cu12 nvidia-cudnn-cu12",
            ", ".join(faltantes),
        )
        return False
    return True


def _is_cuda_runtime_failure(exc: Exception) -> bool:
    """Distingue un fallo por CUDA de un fallo real de transcripción."""
    mensaje = str(exc).lower()
    return "cublas" in mensaje or "cudnn" in mensaje or "cuda" in mensaje


def _explain_load_failure(exc: Exception, options: TranscriptionOptions) -> str:
    """Traduce los fallos de carga más habituales a algo accionable."""
    detalle = str(exc)
    lowered = detalle.lower()

    if "out of memory" in lowered or "cuda" in lowered:
        return (
            f"No hay memoria suficiente en la GPU para el modelo «{options.model}». "
            f'Probá con un modelo más chico o poné device = "cpu" en la configuración.\n\n'
            f"Detalle: {detalle}"
        )
    if "connection" in lowered or "resolve" in lowered or "network" in lowered:
        tamano = MODEL_SIZES_MB.get(options.model, 0)
        return (
            f"No se pudo descargar el modelo «{options.model}»"
            + (f" ({tamano} MB)" if tamano else "")
            + ". Comprobá la conexión a internet; la descarga solo hace falta la primera vez.\n\n"
            f"Detalle: {detalle}"
        )
    return f"No se pudo cargar el modelo «{options.model}»: {detalle}"
