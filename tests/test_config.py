"""La configuración nunca impide el arranque, salvo con un TOML roto.

Y dos reglas de seguridad que pisan a la anterior: la charla no sale de la
máquina, y un hash de contraseña roto no vuelve al de fábrica.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ce_ce.core.config import Config, ConfigError, cargar, es_direccion_local, guardar
from ce_ce.core.seguridad import pin


def escribir(ruta: Path, contenido: str) -> Path:
    archivo = ruta / "config.toml"
    archivo.write_text(contenido, encoding="utf-8")
    return archivo


def test_sin_archivo_se_usan_los_valores_de_fabrica(tmp_path: Path) -> None:
    assert cargar(tmp_path / "no-existe.toml") == Config()


def test_lo_guardado_se_vuelve_a_leer_igual(tmp_path: Path) -> None:
    archivo = tmp_path / "config.toml"
    guardar(Config(), archivo)
    assert cargar(archivo) == Config()


def test_los_dispositivos_de_audio_se_eligen(tmp_path: Path) -> None:
    leida = cargar(
        escribir(
            tmp_path,
            '[audio]\nmicrofono = "alsa_input.pci-0000_00_1f.3.analog-stereo"\n'
            'salida = "bluez_output.AA_BB_CC_DD_EE_FF.1"\n',
        )
    )
    assert leida.audio.salida == "bluez_output.AA_BB_CC_DD_EE_FF.1"
    assert leida.audio.microfono.startswith("alsa_input")
    assert leida.audio.si_falta_la_salida == "callar"


def test_claves_y_secciones_desconocidas_se_ignoran(tmp_path: Path) -> None:
    leida = cargar(escribir(tmp_path, '[otra]\nx = 1\n[cerebro]\nninguna = 2\nmodelo = "m"\n'))
    assert leida.cerebro.modelo == "m"


def test_un_tipo_equivocado_cae_al_de_fabrica(tmp_path: Path) -> None:
    leida = cargar(escribir(tmp_path, '[seguridad]\nintentos = "tres"\n'))
    assert leida.seguridad.intentos == Config().seguridad.intentos


def test_los_valores_se_acotan(tmp_path: Path) -> None:
    leida = cargar(escribir(tmp_path, "[seguridad]\nintentos = 50\n[cerebro]\ntemperatura = 9\n"))
    assert leida.seguridad.intentos == 5
    assert leida.cerebro.temperatura == 2.0


def test_un_toml_roto_detiene_con_un_mensaje_claro(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="sintaxis"):
        cargar(escribir(tmp_path, "[cerebro\n"))


@pytest.mark.parametrize(
    "direccion",
    [
        "https://api.ejemplo.com",
        "http://192.168.0.10:11434",
        "http://127.0.0.1.nip.io",
        "ftp://127.0.0.1",
    ],
)
def test_una_direccion_fuera_de_la_maquina_se_descarta(tmp_path: Path, direccion: str) -> None:
    leida = cargar(escribir(tmp_path, f'[cerebro]\ndireccion = "{direccion}"\n'))
    assert leida.cerebro.direccion == Config().cerebro.direccion


@pytest.mark.parametrize(
    "direccion", ["http://127.0.0.1:11434", "http://localhost:8080", "http://[::1]:11434"]
)
def test_las_direcciones_locales_valen(direccion: str) -> None:
    assert es_direccion_local(direccion)


def test_un_hash_roto_no_vuelve_al_de_fabrica(tmp_path: Path) -> None:
    leida = cargar(escribir(tmp_path, '[seguridad]\npin_hash = "me lo olvidé"\n'))
    assert leida.seguridad.pin_hash == "me lo olvidé"
    assert not pin.verificar("2020", leida.seguridad.pin_hash)


def test_la_voz_de_fabrica_es_la_propia_y_lee_desde_el_arranque() -> None:
    assert Config().voz.voz == "es_AR-cece"
    assert Config().voz.leer


def test_una_voz_desconocida_vuelve_a_la_de_fabrica(tmp_path: Path) -> None:
    leida = cargar(escribir(tmp_path, '[voz]\nvoz = "no-existe"\nvelocidad = 9\n'))
    assert leida.voz.voz == "es_AR-cece"
    assert leida.voz.velocidad == 2.0


def test_el_dictado_arranca_con_base_y_enviando_solo() -> None:
    assert Config().dictado.modelo == "base"
    assert Config().dictado.enviar_solo


def test_un_modelo_de_dictado_desconocido_vuelve_a_base(tmp_path: Path) -> None:
    leida = cargar(escribir(tmp_path, '[dictado]\nmodelo = "enorme"\nenviar_solo = false\n'))
    assert leida.dictado.modelo == "base" and not leida.dictado.enviar_solo


def test_la_escucha_continua_arranca_apagada_y_se_apaga_con_bateria() -> None:
    assert not Config().dictado.escucha_continua
    assert Config().dictado.apagar_con_bateria


def test_claude_viene_apagado_y_con_un_modelo_conocido(tmp_path: Path) -> None:
    assert not Config().claude.usar  # la charla sale de la máquina: lo prende el usuario
    leida = cargar(escribir(tmp_path, '[claude]\nusar = true\nmodelo = "gpt"\n'))
    assert leida.claude.usar
    assert leida.claude.modelo == "sonnet"
    assert cargar(escribir(tmp_path, '[claude]\nmodelo = "opus"\n')).claude.modelo == "opus"


def test_la_espera_despues_de_cece_se_acota(tmp_path: Path) -> None:
    assert Config().dictado.espera_del_pedido == 6
    leida = cargar(escribir(tmp_path, "[dictado]\nespera_del_pedido = 120\n"))
    assert leida.dictado.espera_del_pedido == 30


def test_el_tema_de_cece(tmp_path: Path) -> None:
    assert Config().general.tema == "sistema"
    assert cargar(escribir(tmp_path, '[general]\ntema = "oscuro"\n')).general.tema == "oscuro"
    assert cargar(escribir(tmp_path, '[general]\ntema = "violeta"\n')).general.tema == "sistema"
