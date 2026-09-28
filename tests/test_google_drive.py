"""Google Drive (sysint/google_drive.py) con una API de mentira."""

from __future__ import annotations

import json
import time
import urllib.parse
from pathlib import Path
from typing import Any

import pytest

from ce_ce.core.herramientas.nube import Archivo, SinNube
from ce_ce.sysint import oauth
from ce_ce.sysint.google import PERMISOS, CuentaDeGoogle
from ce_ce.sysint.google_drive import CARPETA, PARTE, GoogleDrive

# Mi unidad: raíz R → Casa (C) → Viejos (V) → contrato.pdf (F1); y un Doc (D1) en la raíz.
ARCHIVOS: dict[str, dict[str, Any]] = {
    "R": {"id": "R", "name": "Mi unidad"},
    "C": {"id": "C", "name": "Casa", "mimeType": CARPETA, "parents": ["R"]},
    "V": {"id": "V", "name": "Viejos", "mimeType": CARPETA, "parents": ["C"]},
    "F1": {"id": "F1", "name": "contrato.pdf", "mimeType": "application/pdf", "size": "2048",
           "parents": ["V"], "webViewLink": "https://drive/F1"},
    "D1": {"id": "D1", "name": "Presupuesto", "mimeType": "application/vnd.google-apps.document",
           "parents": ["R"], "webViewLink": "https://docs/D1"},
}  # fmt: skip


class Drive:
    """Contesta lo que pide GoogleDrive; anota los pedidos."""

    def __init__(self) -> None:
        self.pedidos: list[tuple[str, str, dict[str, Any]]] = []
        self.consultas: list[str] = []

    def __call__(self, metodo: str, url: str, **kw: Any) -> tuple[int, Any]:
        self.pedidos.append((metodo, url, kw))
        partes = urllib.parse.urlparse(url)
        consulta = urllib.parse.parse_qs(partes.query)
        if partes.path.endswith("/files") and "q" in consulta:
            q = consulta["q"][0]
            self.consultas.append(q)
            if "in parents" in q:
                padre = q.split("'")[1]
                hijos = [a for a in ARCHIVOS.values() if padre in a.get("parents", [])]
                if "name = '" in q:
                    nombre = q.split("name = '")[1].split("'")[0]
                    hijos = [a for a in hijos if a["name"] == nombre]
                return 200, {"files": hijos}
            buscado = q.split("'")[1].lower()
            return 200, {"files": [a for a in ARCHIVOS.values() if buscado in a["name"].lower()]}
        if metodo == "POST" and partes.path == "/drive/v3/files":
            return 200, {"id": "K"}  # una carpeta nueva
        if partes.path.endswith("/files/root"):
            return 200, {"id": "R"}
        if "/permissions" in partes.path:
            return 200, {"id": "p"}
        id_ = partes.path.rsplit("/", 1)[-1]
        if metodo == "PATCH":
            return 200, {**ARCHIVOS.get(id_, {}), **(kw.get("json_") or {})}
        if partes.path.endswith("/upload/drive/v3/files"):
            return 200, {"id": "N", "name": "notas.txt", "parents": ["C"]}
        return (200, ARCHIVOS[id_]) if id_ in ARCHIVOS else (404, {"error": {"message": "no"}})


class DriveConCuenta(Drive):
    """Además, quién es la cuenta (lo que se pregunta al conectar)."""

    def __call__(self, metodo: str, url: str, **kw: Any) -> tuple[int, Any]:
        if "/about" in url:
            return 200, {"user": {"emailAddress": "lucia@example.com"}}
        return super().__call__(metodo, url, **kw)


def conectada(tmp_path: Path) -> Path:
    archivo = tmp_path / "google_drive.json"
    oauth.guardar(
        archivo,
        {"client_id": "cid", "secreto": "sec", "access_token": "a", "refresh_token": "r",
         "vence": time.time() + 3600, "cuenta": "lucia@example.com",
         "scope": " ".join(PERMISOS)},
    )  # fmt: skip
    return archivo


def drive(tmp_path: Path, api: Drive, transferir: Any = None) -> GoogleDrive:
    archivo = conectada(tmp_path)
    return GoogleDrive(pedir=api, archivo=lambda: archivo, transferir=transferir)


def test_busca_por_nombre_y_contenido_y_arma_la_ruta(tmp_path: Path) -> None:
    api = Drive()
    nube = drive(tmp_path, api)
    assert nube.estado() == "Conectada: lucia@example.com"
    [encontrado] = nube.buscar("contrato")
    assert encontrado == Archivo(
        "F1", "contrato.pdf", "Casa/Viejos", False, 2048, "https://drive/F1"
    )
    assert (
        "fullText contains 'contrato'" in api.consultas[0] and "trashed = false" in api.consultas[0]
    )
    busqueda = next(url for m, url, kw in api.pedidos if "fullText" in urllib.parse.unquote(url))
    assert "orderBy" not in busqueda  # con «fullText», Drive no deja ordenar
    nube.buscar("lo de Lucía's")  # la comilla, escapada
    assert "name contains 'lo de Lucía\\'s'" in api.consultas[-1]


def test_listar_una_carpeta_por_su_ruta(tmp_path: Path) -> None:
    nube = drive(tmp_path, Drive())
    assert [a.nombre for a in nube.listar("Casa/Viejos")] == ["contrato.pdf"]
    with pytest.raises(SinNube, match="No encontré la carpeta"):
        nube.listar("Casa/Nada")


def test_los_documentos_de_google_se_exportan_y_nada_se_pisa(tmp_path: Path) -> None:
    bajados: list[str] = []

    def transferir(
        metodo: str, url: str, acceso: str, **kw: Any
    ) -> tuple[int, dict[str, str], bytes]:
        bajados.append(url)
        kw["destino"].write_text("contenido")
        return 200, {}, b""

    nube = drive(tmp_path, Drive(), transferir)
    (tmp_path / "Presupuesto.docx").write_text("el mío")
    guardado = nube.bajar(Archivo("D1", "Presupuesto"), tmp_path)
    assert guardado.name == "Presupuesto (1).docx"
    assert (tmp_path / "Presupuesto.docx").read_text() == "el mío"
    assert "/export?mimeType=application/vnd.openxmlformats" in bajados[0]
    nube.bajar(Archivo("F1", "contrato.pdf"), tmp_path)
    assert bajados[1].endswith("/files/F1?alt=media")


def test_subir_chico_en_un_pedido_y_grande_por_partes(tmp_path: Path) -> None:
    api = Drive()
    partes: list[str] = []

    def transferir(
        metodo: str, url: str, acceso: str, **kw: Any
    ) -> tuple[int, dict[str, str], bytes]:
        if metodo == "POST":
            return 200, {"Location": "https://subida/1"}, b""
        partes.append(kw["cabeceras"]["Content-Range"])
        final = kw["cabeceras"]["Content-Range"].endswith(f"-{PARTE + 9}/{PARTE + 10}")
        cuerpo = json.dumps({"id": "G", "name": "video.mp4", "parents": ["R"]}).encode()
        return (200, {}, cuerpo) if final else (308, {}, b"")

    nube = drive(tmp_path, api, transferir)
    chico = tmp_path / "notas.txt"
    chico.write_text("hola")
    assert nube.subir(chico, "Casa").carpeta == "Casa"
    cuerpo = next(kw for m, url, kw in api.pedidos if "uploadType=multipart" in url)["datos"]
    assert b'"parents": ["C"]' in cuerpo and b"hola" in cuerpo
    grande = tmp_path / "video.mp4"
    grande.write_bytes(b"x" * (PARTE + 10))
    assert nube.subir(grande, "").nombre == "video.mp4"
    assert partes == [
        f"bytes 0-{PARTE - 1}/{PARTE + 10}",
        f"bytes {PARTE}-{PARTE + 9}/{PARTE + 10}",
    ]


def test_compartir_es_de_solo_lectura_y_borrar_va_a_la_papelera(tmp_path: Path) -> None:
    api = Drive()
    nube = drive(tmp_path, api)
    assert nube.enlace(Archivo("F1", "contrato.pdf")) == "https://drive/F1"
    permiso = next(kw for m, url, kw in api.pedidos if "/permissions" in url)
    assert permiso["json_"] == {"role": "reader", "type": "anyone"}
    nube.borrar(Archivo("F1", "contrato.pdf"))
    metodo, url, kw = api.pedidos[-1]
    assert metodo == "PATCH" and kw["json_"] == {"trashed": True}  # nunca DELETE: sin vuelta
    assert not any(m == "DELETE" for m, _u, _k in api.pedidos)


def test_renombrar_no_pisa_y_mover_cambia_de_padre(tmp_path: Path) -> None:
    api = Drive()
    nube = drive(tmp_path, api)
    with pytest.raises(SinNube, match="no lo piso"):
        nube.renombrar(Archivo("D1", "Presupuesto"), "Casa", None)  # ya hay una «Casa»
    nube.renombrar(Archivo("F1", "contrato.pdf"), "firmado.pdf", "Casa")
    metodo, url, kw = next(p for p in api.pedidos if p[0] == "PATCH")
    assert metodo == "PATCH" and "addParents=C" in url and "removeParents=V" in url
    assert kw["json_"] == {"name": "firmado.pdf"}


def test_se_renueva_con_el_secreto_y_sin_cuenta_lo_dice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archivo = conectada(tmp_path)
    datos = oauth.leer(archivo)
    assert datos is not None
    oauth.guardar(archivo, {**datos, "vence": 0})
    usados: list[tuple[str, str, str]] = []

    def renovar(_s: Any, client_id: str, refresco: str, secreto: str = "") -> dict[str, Any]:
        usados.append((client_id, refresco, secreto))
        return {"access_token": "nuevo", "vence": time.time() + 3600}

    monkeypatch.setattr(oauth, "renovar", renovar)
    api = Drive()
    GoogleDrive(pedir=api, archivo=lambda: archivo).buscar("x")
    assert usados == [("cid", "r", "sec")]
    assert api.pedidos[0][2]["acceso"] == "nuevo"
    sin = GoogleDrive(pedir=api, archivo=lambda: tmp_path / "no.json")
    assert not sin.conectada() and sin.estado() == "Sin conectar"
    with pytest.raises(SinNube, match="Preferencias → Cuentas"):
        sin.buscar("x")


def test_reconectar_reusa_lo_guardado_y_el_aviso_es_uno_por_conexion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archivo = conectada(tmp_path)
    pedidos: list[tuple[str, str]] = []

    def iniciar(_s: Any, client_id: str, _abrir: Any, secreto: str = "") -> dict[str, Any]:
        pedidos.append((client_id, secreto))
        return {"access_token": "a2", "refresh_token": "r2", "vence": time.time() + 3600}

    monkeypatch.setattr(oauth, "iniciar_sesion", iniciar)
    api = DriveConCuenta()
    nube = GoogleDrive(pedir=api, archivo=lambda: archivo)
    assert nube.reconectar(lambda _u: None) == "lucia@example.com"
    assert pedidos == [("cid", "sec")]  # sin volver a pegar nada
    desde = nube.pendiente_de_aviso()
    assert desde is not None and abs(desde - time.time()) < 5
    nube.marcar_avisado()
    assert nube.pendiente_de_aviso() is None  # una vez por conexión
    nube.reconectar(lambda _u: None)
    assert nube.pendiente_de_aviso() is not None  # la conexión nueva vuelve a avisar


def test_existe_y_crear_la_carpeta_de_cece(tmp_path: Path) -> None:
    api = Drive()
    nube = drive(tmp_path, api)
    assert nube.existe_carpeta("Casa/Viejos") and not nube.existe_carpeta("CeCe")
    nube.crear_carpeta("CeCe")
    creada = next(
        kw for m, url, kw in api.pedidos if m == "POST" and url.endswith("/files?fields=id")
    )
    assert creada["json_"] == {"name": "CeCe", "mimeType": CARPETA, "parents": ["R"]}
    nube.crear_carpeta("Casa")  # ya está: no se crea otra
    assert sum(1 for m, url, _ in api.pedidos if m == "POST" and "/files?fields=id" in url) == 1


def test_un_acceso_de_antes_sirve_para_drive_y_pide_reconectar_para_el_resto(
    tmp_path: Path,
) -> None:
    """Los accesos guardados antes del 27/09/2026 eran sólo de Drive, y no
    anotaban los permisos."""
    archivo = tmp_path / "google.json"
    oauth.guardar(archivo, {"access_token": "a", "vence": time.time() + 3600, "cuenta": "x"})
    cuenta = CuentaDeGoogle(pedir=Drive(), archivo=lambda: archivo)
    assert GoogleDrive(pedir=Drive(), archivo=lambda: archivo).conectada()
    from ce_ce.sysint.google import CALENDAR

    assert "Reconectar" in (cuenta.falta_permiso(CALENDAR) or "")
    assert "falta permiso para Calendar, la lista de calendarios, Tareas" in cuenta.estado()


def test_el_archivo_de_antes_se_renombra(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from ce_ce.sysint import google

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    viejo = tmp_path / "ce-ce" / "google_drive.json"
    viejo.parent.mkdir(parents=True)
    viejo.write_text("{}")
    assert google._archivo().name == "google.json" and not viejo.exists()
