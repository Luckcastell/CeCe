"""El dictado sin micrófono: cómo se arma la captura."""

from __future__ import annotations

from ce_ce.core.audio.devices import AudioDevice, DeviceKind
from ce_ce.core.dictation.capture import MicrophoneStream


def test_sin_microfono_elegido_captura_del_predeterminado() -> None:
    descripcion = MicrophoneStream(
        AudioDevice("", "", "", DeviceKind.MICROPHONE)
    ).build_description()
    assert descripcion.startswith("pipewiresrc !") and "target-object" not in descripcion


def test_con_microfono_elegido_captura_de_ese() -> None:
    microfono = AudioDevice("alsa_input.x", "alsa_input.x", "Mic", DeviceKind.MICROPHONE)
    assert "target-object=alsa_input.x" in MicrophoneStream(microfono).build_description()
