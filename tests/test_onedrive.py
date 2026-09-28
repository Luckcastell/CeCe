"""OneDrive (sysint/onedrive.py) con un Microsoft Graph y un GNOME de mentira."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest

from ce_ce.core.herramientas.nube import Archivo, SinNube
from ce_ce.sysint import oauth
from ce_ce.sysint.onedrive import PARTE, CuentaDeGnome, OneDrive

GNOME = CuentaDeGnome("/org/gnome/OnlineAccounts/Accounts/a", "lucia@example.com", True, False)


class Graph:
    """Contesta según el método y el comienzo de la ruta; anota los pedidos."""

    def __init__(self, respuestas: dict[tuple[str, str], tuple[int, Any]]) -> None:
        self.respuestas = respuestas
        self.pedidos: list[tuple[str, str, dict[str, Any]]] = []

    def __call__(self, metodo: str, url: str, **kw: Any) -> tuple[int, Any]:
        self.pedidos.append((metodo, url, kw))
        for (m, comienzo), respuesta in self.respuestas.items():
            if m == metodo and comienzo in url:
                return respuesta
        return 404, {"error": {"message": "no está"}}


def onedrive(graph: Graph, tmp_path: Path, gnome: CuentaDeGnome | None = GNOME) -> OneDrive:
    return OneDrive(
        pedir=graph,
        gnome=lambda: gnome,
        acceso_gnome=lambda _c: "acceso-de-gnome",
        archivo=lambda: tmp_path / "onedrive.json",
        bajar_url=_bajar,
    )


def _bajar(url: str, destino: Path) -> None:
    destino.write_text(f"bajado de {url}")


ITEM = {
    "id": "A1",
    "name": "contrato.pdf",
    "file": {},
    "size": 2048,
    "webUrl": "https://onedrive.live.com/contrato",
    "parentReference": {"path": "/drive/root:/Casa/Mis%20papeles"},
}


def test_por_gnome_usa_el_acceso_de_gnome_y_busca(tmp_path: Path) -> None:
    graph = Graph({("GET", "/search(q="): (200, {"value": [ITEM]})})
    nube = onedrive(graph, tmp_path)
    assert nube.fuente() == "gnome" and nube.conectada()
    assert nube.estado() == "Conectada por GNOME: lucia@example.com"
    [encontrado] = nube.buscar("contrato de Lucía's")
    assert encontrado == Archivo(
        "A1", "contrato.pdf", "Casa/Mis papeles", False, 2048, "https://onedrive.live.com/contrato"
    )
    metodo, url, kw = graph.pedidos[0]
    assert "q='contrato%20de%20Luc%C3%ADa%27%27s'" in url  # la comilla, doble y codificada
    assert kw["acceso"] == "acceso-de-gnome"


def test_sin_archivos_prendido_no_cuenta_como_conectada(tmp_path: Path) -> None:
    apagada = CuentaDeGnome("/a", "lucia@example.com", False, False)
    nube = onedrive(Graph({}), tmp_path, apagada)
    assert not nube.conectada()
    assert "prendé «Archivos»" in nube.estado()
    assert onedrive(Graph({}), tmp_path, None).estado() == "Sin conectar"


def test_la_app_propia_manda_y_se_renueva_al_vencer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    oauth.guardar(
        tmp_path / "onedrive.json",
        {"client_id": "cid", "access_token": "viejo", "refresh_token": "r1", "vence": 0,
         "cuenta": "lucia@example.com"},
    )  # fmt: skip
    renovados: list[tuple[str, str]] = []

    def renovar(_servicio: Any, client_id: str, refresco: str, secreto: str = "") -> dict[str, Any]:
        renovados.append((client_id, refresco))
        return {"access_token": "nuevo", "refresh_token": "r2", "vence": time.time() + 3600}

    monkeypatch.setattr(oauth, "renovar", renovar)
    graph = Graph({("GET", "/children"): (200, {"value": []})})
    nube = onedrive(graph, tmp_path)
    assert nube.fuente() == "propia"
    assert nube.estado() == "Conectada con tu app: lucia@example.com"
    nube.listar("")
    assert renovados == [("cid", "r1")]
    assert graph.pedidos[0][2]["acceso"] == "nuevo"
    guardado = oauth.leer(tmp_path / "onedrive.json")
    assert guardado is not None and guardado["refresh_token"] == "r2"
    assert (tmp_path / "onedrive.json").stat().st_mode & 0o777 == 0o600
    nube.desconectar()
    assert nube.fuente() == "gnome"  # vuelve a la de GNOME


def test_bajar_no_pisa_lo_que_ya_esta(tmp_path: Path) -> None:
    graph = Graph({("GET", "/items/A1"): (200, {"@microsoft.graph.downloadUrl": "https://x/y"})})
    nube = onedrive(graph, tmp_path)
    (tmp_path / "contrato.pdf").write_text("el mío")
    archivo = Archivo("A1", "contrato.pdf")
    guardado = nube.bajar(archivo, tmp_path)
    assert guardado.name == "contrato (1).pdf"
    assert (tmp_path / "contrato.pdf").read_text() == "el mío"
    assert guardado.read_text() == "bajado de https://x/y"


def test_subir_chico_de_una_y_grande_por_partes(tmp_path: Path) -> None:
    chico = tmp_path / "notas.txt"
    chico.write_text("hola")
    graph = Graph(
        {
            ("PUT", "/root:/Facu/notas.txt:/content"): (201, {"id": "N", "name": "notas.txt"}),
            ("POST", "/createUploadSession"): (200, {"uploadUrl": "https://subida/1"}),
            ("PUT", "https://subida/1"): (202, {}),
        }
    )
    nube = onedrive(graph, tmp_path)
    assert nube.subir(chico, "Facu").nombre == "notas.txt"
    assert "conflictBehavior=rename" in graph.pedidos[0][1]  # nunca pisa
    grande = tmp_path / "video.mp4"
    grande.write_bytes(b"x" * (PARTE + 10))
    graph.respuestas[("PUT", "https://subida/1")] = (202, {})
    nube.subir(grande, "")
    partes = [kw for m, url, kw in graph.pedidos if url == "https://subida/1"]
    assert [p["cabeceras"]["Content-Range"] for p in partes] == [
        f"bytes 0-{PARTE - 1}/{PARTE + 10}",
        f"bytes {PARTE}-{PARTE + 9}/{PARTE + 10}",
    ]
    assert all("acceso" not in p for p in partes)  # la dirección ya autoriza


def test_el_enlace_es_de_solo_lectura_y_si_no_dejan_publico_de_la_organizacion(
    tmp_path: Path,
) -> None:
    graph = Graph({("POST", "/createLink"): (200, {"link": {"webUrl": "https://1drv.ms/abc"}})})
    nube = onedrive(graph, tmp_path)
    assert nube.enlace(Archivo("A1", "contrato.pdf")) == "https://1drv.ms/abc"
    assert graph.pedidos[0][2]["json_"] == {"type": "view", "scope": "anonymous"}

    class SinPublico(Graph):
        def __call__(self, metodo: str, url: str, **kw: Any) -> tuple[int, Any]:
            self.pedidos.append((metodo, url, kw))
            if kw.get("json_", {}).get("scope") == "anonymous":
                return 403, {"error": {"message": "no permitido"}}
            return 200, {"link": {"webUrl": "https://empresa/abc"}}

    otra = onedrive(SinPublico({}), tmp_path)
    assert otra.enlace(Archivo("A1", "contrato.pdf")) == "https://empresa/abc"


def test_borrar_va_a_la_papelera_y_los_errores_dicen_por_que(tmp_path: Path) -> None:
    graph = Graph({("DELETE", "/items/A1"): (204, None)})
    nube = onedrive(graph, tmp_path)
    nube.borrar(Archivo("A1", "contrato.pdf"))
    with pytest.raises(SinNube, match="no está"):
        nube.borrar(Archivo("B2", "otro.pdf"))


def test_sin_ninguna_cuenta_lo_dice(tmp_path: Path) -> None:
    nube = onedrive(Graph({}), tmp_path, None)
    with pytest.raises(SinNube, match="Preferencias → Cuentas"):
        nube.buscar("x")


def test_renombrar_y_mover_sin_pisar(tmp_path: Path) -> None:
    graph = Graph(
        {
            ("GET", "/root:/Casa?"): (200, {"id": "CASA", "folder": {}}),
            ("PATCH", "/items/A1"): (200, {**ITEM, "name": "firmado.pdf"}),
        }
    )
    nube = onedrive(graph, tmp_path)
    nuevo = nube.renombrar(Archivo("A1", "contrato.pdf"), "firmado.pdf", "Casa")
    assert nuevo.nombre == "firmado.pdf"
    assert graph.pedidos[-1][2]["json_"] == {
        "name": "firmado.pdf",
        "parentReference": {"id": "CASA"},
    }
    graph.respuestas[("PATCH", "/items/A1")] = (409, {"error": {"message": "Name already exists"}})
    with pytest.raises(SinNube, match="no lo piso"):
        nube.renombrar(Archivo("A1", "contrato.pdf"), "firmado.pdf", None)


def test_existe_y_crear_la_carpeta_de_cece(tmp_path: Path) -> None:
    graph = Graph(
        {
            ("GET", "/root:/CeCe?"): (200, {"id": "K", "folder": {}}),
            ("POST", "/root/children"): (409, {"error": {"message": "nameAlreadyExists"}}),
        }
    )
    nube = onedrive(graph, tmp_path)
    assert nube.existe_carpeta("CeCe") and not nube.existe_carpeta("Nada")
    nube.crear_carpeta("CeCe")  # ya estaba (409): no pasa nada
    assert graph.pedidos[-1][2]["json_"]["@microsoft.graph.conflictBehavior"] == "fail"
