"""Spotify: conectar la cuenta y encontrar por nombre, sin salir a internet."""

from __future__ import annotations

import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from ce_ce.sysint import spotify


@pytest.fixture(autouse=True)
def datos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    return tmp_path


def test_el_inicio_de_sesion_vuelve_por_el_navegador_y_guarda_el_acceso(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pedidos: list[dict[str, str]] = []

    def pedir_token(formulario: dict[str, str]) -> dict[str, Any]:
        pedidos.append(formulario)
        return {"access_token": "a", "refresh_token": "r", "expires_in": 3600}

    monkeypatch.setattr(spotify, "_pedir_token", pedir_token)
    monkeypatch.setattr(spotify, "_api", lambda ruta, p=None: {"display_name": "Luck"})

    def navegador(url: str) -> None:
        """Como el usuario autorizando: Spotify lo manda de vuelta con el código."""
        consulta = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        assert consulta["code_challenge_method"] == ["S256"]
        assert consulta["redirect_uri"] == [spotify.REDIRECCION]

        def volver() -> None:
            time.sleep(0.3)
            estado = consulta["state"][0]
            urllib.request.urlopen(f"{spotify.REDIRECCION}?code=abc&state={estado}", timeout=5)

        threading.Thread(target=volver, daemon=True).start()

    assert spotify.iniciar_sesion("mi-client-id", navegador) == "Luck"
    assert spotify.conectada()
    assert pedidos[0]["code"] == "abc" and "code_verifier" in pedidos[0]
    # Sólo el usuario puede leer el archivo con el acceso a su cuenta.
    assert (spotify._archivo().stat().st_mode & 0o077) == 0
    spotify.desconectar()
    assert not spotify.conectada()


def test_primero_busca_en_las_playlists_del_usuario(monkeypatch: pytest.MonkeyPatch) -> None:
    def api(ruta: str, parametros: Any = None) -> Any:
        if ruta == "/me/playlists":
            return {
                "items": [
                    {
                        "name": "Mix Activo",
                        "uri": "spotify:playlist:mia",
                        "owner": {"display_name": "Luck"},
                    }
                ],
                "next": None,
            }
        return {"playlists": {"items": [{"name": "Mix Activo 2024", "uri": "spotify:playlist:otra",
                                         "owner": {"display_name": "Alguien"}}]}}  # fmt: skip

    monkeypatch.setattr(spotify, "_api", api)
    encontrado = spotify.buscar("mix activo")
    assert encontrado is not None and encontrado.uri == "spotify:playlist:mia"
    assert encontrado.decir() == "la playlist «Mix Activo» de Luck"


def test_si_no_es_suya_busca_en_todo_spotify(monkeypatch: pytest.MonkeyPatch) -> None:
    def api(ruta: str, parametros: Any = None) -> Any:
        if ruta == "/me/playlists":
            return {"items": [], "next": None}
        return {
            "artists": {"items": [{"name": "Luis Alberto Spinetta", "uri": "spotify:artist:1"}]},
            "tracks": {"items": [{"name": "Muchacha", "uri": "spotify:track:2",
                                  "artists": [{"name": "Luis Alberto Spinetta"}]}]},
        }  # fmt: skip

    monkeypatch.setattr(spotify, "_api", api)
    encontrado = spotify.buscar("Spinetta")
    assert encontrado is not None and encontrado.tipo == "artist"


def test_sin_cuenta_la_herramienta_abre_la_busqueda() -> None:
    from types import SimpleNamespace

    from ce_ce.core.herramientas.equipo import herramientas_del_equipo

    abiertas: list[str] = []
    equipo = SimpleNamespace(
        ErrorDelEquipo=RuntimeError, abrir=abiertas.append, estado=lambda: "", red=lambda: ""
    )
    herramienta = next(
        h for h in herramientas_del_equipo(equipo=equipo, musica=SimpleNamespace())
        if h.nombre == "reproducir_en_spotify"
    )  # fmt: skip
    resultado = herramienta.ejecutar(que="Mix Activo")
    assert abiertas == ["spotify:search:Mix%20Activo"]
    assert "no está conectado" in resultado and herramienta.internet
