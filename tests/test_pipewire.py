"""El puerto activo de cada salida, desde un volcado de pw-dump sin PipeWire."""

from __future__ import annotations

from ce_ce.sysint.pipewire import puertos_desde

# Recortado de un `pw-dump` real de esta notebook, con los auriculares enchufados.
VOLCADO = [
    {
        "id": 56,
        "type": "PipeWire:Interface:Device",
        "info": {
            "params": {
                "Route": [
                    {"direction": "Input", "device": 0, "description": "Micrófono interno"},
                    {"direction": "Output", "device": 7, "description": "Auriculares"},
                ]
            }
        },
    },
    {
        "id": 52,
        "type": "PipeWire:Interface:Node",
        "info": {
            "props": {
                "media.class": "Audio/Sink",
                "node.name": "alsa_output.pci-0000_00_1f.3.analog-stereo",
                "device.id": 56,
                "card.profile.device": 7,
            }
        },
    },
    {
        "id": 44,
        "type": "PipeWire:Interface:Node",
        "info": {
            "props": {
                "media.class": "Audio/Source",
                "node.name": "alsa_input.pci-0000_00_1f.3.analog-stereo",
                "device.id": 56,
                "card.profile.device": 0,
            }
        },
    },
    {
        "id": 90,
        "type": "PipeWire:Interface:Node",
        "info": {"props": {"media.class": "Audio/Sink", "node.name": "bluez_output.AA.1"}},
    },
]


def test_la_salida_y_el_microfono_internos_dicen_su_puerto() -> None:
    assert puertos_desde(VOLCADO) == {
        "alsa_output.pci-0000_00_1f.3.analog-stereo": "Auriculares",
        "alsa_input.pci-0000_00_1f.3.analog-stereo": "Micrófono interno",
    }


def test_un_volcado_raro_no_rompe() -> None:
    assert puertos_desde([{"type": "PipeWire:Interface:Node", "info": None}, {}]) == {}
