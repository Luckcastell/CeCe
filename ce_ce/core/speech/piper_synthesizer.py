"""Síntesis de voz con Piper (ONNX).

Piper devuelve el audio por trozos a medida que lo genera, así que a diferencia
de la transcripción el avance y la cancelación son de grano fino.
"""

from __future__ import annotations

import logging
import wave
from pathlib import Path
from typing import Any

from ce_ce.core import paths
from ce_ce.core.speech.models import SpeechOptions, SpeechResult
from ce_ce.core.speech.synthesizer import (
    CancelCheck,
    ProgressCallback,
    SpeechCancelled,
    SpeechError,
    SpeechSynthesizer,
    VoiceNotAvailable,
)
from ce_ce.core.speech.voices import VOCES_PROPIAS, voice_size_mb
from ce_ce.core.text import split_chunks

log = logging.getLogger(__name__)

# Un texto muy largo tarda mucho y consume memoria; se parte en fragmentos por
# frases para poder informar del avance y atender la cancelación.
_CHUNK_CHARS = 400


def voices_dir() -> Path:
    return paths.voces_dir()


def _import_piper() -> Any:
    try:
        from piper import PiperVoice
    except ImportError as exc:
        raise SpeechError("Falta piper-tts. Instalalo con: uv add piper-tts") from exc
    return PiperVoice


class PiperSynthesizer(SpeechSynthesizer):
    def __init__(self) -> None:
        self._voice: Any = None
        self._loaded_key = ""

    # ---- voces -----------------------------------------------------------

    def _model_path(self, voice: str) -> Path:
        return voices_dir() / f"{voice}.onnx"

    def is_voice_ready(self, voice: str) -> bool:
        modelo = self._model_path(voice)
        return modelo.exists() and modelo.with_suffix(".onnx.json").exists()

    def download_voice(self, voice: str, on_progress: ProgressCallback | None = None) -> None:
        """Baja la voz al directorio de modelos de la aplicación."""
        if self.is_voice_ready(voice):
            return
        if voice in VOCES_PROPIAS:
            raise VoiceNotAvailable(
                f"La voz «{voice}» es propia: no se baja de internet. Copiá "
                f"{voice}.onnx y {voice}.onnx.json a {voices_dir()}."
            )

        try:
            from piper.download_voices import download_voice as piper_download
        except ImportError as exc:
            raise SpeechError("Falta piper-tts. Instalalo con: uv add piper-tts") from exc

        destino = voices_dir()
        destino.mkdir(parents=True, exist_ok=True)
        tamano = voice_size_mb(voice)
        log.info("Descargando la voz %s (%s MB) en %s", voice, tamano or "?", destino)

        try:
            piper_download(voice, destino)
        except Exception as exc:
            raise VoiceNotAvailable(
                f"No se pudo descargar la voz «{voice}»"
                + (f" ({tamano} MB)" if tamano else "")
                + ". Comprobá la conexión a internet; solo hace falta la primera vez.\n\n"
                f"Detalle: {exc}"
            ) from exc

        if not self.is_voice_ready(voice):
            raise VoiceNotAvailable(
                f"La descarga de «{voice}» terminó pero faltan archivos en {destino}."
            )

    def _ensure_voice(self, voice: str) -> Any:
        if self._voice is not None and self._loaded_key == voice:
            return self._voice

        if not self.is_voice_ready(voice):
            self.download_voice(voice)

        piper_voice = _import_piper()
        try:
            cargada = piper_voice.load(self._model_path(voice))
        except Exception as exc:
            raise SpeechError(f"No se pudo cargar la voz «{voice}»: {exc}") from exc

        self._voice = cargada
        self._loaded_key = voice
        return cargada

    def unload(self) -> None:
        self._voice = None
        self._loaded_key = ""

    # ---- síntesis --------------------------------------------------------

    def synthesize(
        self,
        text: str,
        destination: Path,
        options: SpeechOptions,
        on_progress: ProgressCallback | None = None,
        should_cancel: CancelCheck | None = None,
    ) -> SpeechResult:
        limpio = text.strip()
        if not limpio:
            raise SpeechError("No hay texto que leer.")

        voz = self._ensure_voice(options.voice)
        config = _synthesis_config(options)
        fragmentos = split_text(limpio)
        destination.parent.mkdir(parents=True, exist_ok=True)

        sample_rate = int(getattr(voz.config, "sample_rate", 22050))
        total_frames = 0

        try:
            with wave.open(str(destination), "wb") as salida:
                salida.setnchannels(1)
                salida.setsampwidth(2)
                salida.setframerate(sample_rate)

                for indice, fragmento in enumerate(fragmentos):
                    if should_cancel is not None and should_cancel():
                        raise SpeechCancelled("Síntesis cancelada.")

                    for chunk in voz.synthesize(fragmento, syn_config=config):
                        datos = bytes(chunk.audio_int16_bytes)
                        salida.writeframes(datos)
                        total_frames += len(datos) // 2

                    if on_progress is not None:
                        on_progress((indice + 1) / len(fragmentos))
        except SpeechCancelled:
            destination.unlink(missing_ok=True)
            raise
        except Exception as exc:
            destination.unlink(missing_ok=True)
            raise SpeechError(f"Falló la síntesis de voz: {exc}") from exc

        if on_progress is not None:
            on_progress(1.0)

        return SpeechResult(
            path=destination,
            sample_rate=sample_rate,
            duration_ms=int(total_frames / sample_rate * 1000) if sample_rate else 0,
            voice=options.voice,
            characters=len(limpio),
        )


def _synthesis_config(options: SpeechOptions) -> Any:
    from piper.config import SynthesisConfig

    return SynthesisConfig(
        length_scale=options.length_scale,
        volume=options.volume,
    )


def split_text(text: str, max_chars: int = _CHUNK_CHARS) -> list[str]:
    """Parte el texto para sintetizarlo por fragmentos. Ver `core.text`."""
    return split_chunks(text, max_chars)
