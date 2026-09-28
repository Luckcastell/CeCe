"""La nube (core/herramientas/nube.py), con nubes de mentira."""

from __future__ import annotations

from pathlib import Path

import pytest

from ce_ce.core.cerebro.normalizar import normalizar
from ce_ce.core.herramientas.base import Herramienta
from ce_ce.core.herramientas.nube import Archivo, SinNube, _de_que_nube, herramientas_de_la_nube

# Cece trabaja en la carpeta «CeCe» (27/09/2026): lo de las pruebas vive ahí,
# salvo FINAL, que está afuera.
CONTRATO = Archivo("1", "contrato.pdf", "CeCe/Casa", tamano=2048, web="https://nube/contrato")
CONTRATO_VIEJO = Archivo("2", "contrato.pdf", "CeCe/Casa/Viejos", tamano=1024)
NOTAS = Archivo("3", "notas.txt", "CeCe", tamano=10)
FINAL = Archivo("7", "final.pdf", "Facultad", tamano=4096)


class NubeDeMentira:
    def __init__(self, clave: str = "onedrive", nombre: str = "OneDrive", conectada: bool = True):
        self.clave, self.nombre, self._conectada = clave, nombre, conectada
        self.archivos = [CONTRATO, CONTRATO_VIEJO, NOTAS, FINAL]
        self.hecho: list[tuple[str, str]] = []
        self.creadas: list[str] = []

    def conectada(self) -> bool:
        return self._conectada

    def buscar(self, texto: str) -> list[Archivo]:
        return [a for a in self.archivos if texto.lower() in a.nombre.lower()]

    def listar(self, carpeta: str) -> list[Archivo]:
        return [a for a in self.archivos if a.carpeta == carpeta]

    def bajar(self, archivo: Archivo, destino: Path) -> Path:
        self.hecho.append(("bajar", archivo.id))
        return destino / archivo.nombre

    def subir(self, origen: Path, carpeta: str) -> Archivo:
        self.hecho.append(("subir", str(origen)))
        return Archivo("9", origen.name, carpeta)

    def enlace(self, archivo: Archivo) -> str:
        self.hecho.append(("enlace", archivo.id))
        return "https://1drv.ms/abc"

    def borrar(self, archivo: Archivo) -> None:
        self.hecho.append(("borrar", archivo.id))

    def existe_carpeta(self, carpeta: str) -> bool:
        return (
            any(a.carpeta == carpeta or a.carpeta.startswith(carpeta + "/") for a in self.archivos)
            or carpeta in self.creadas
        )

    def crear_carpeta(self, carpeta: str) -> None:
        self.creadas.append(carpeta)

    def renombrar(self, archivo: Archivo, nombre: str, carpeta: str | None) -> Archivo:
        self.hecho.append(("renombrar", f"{archivo.id}→{carpeta}/{nombre}"))
        destino = archivo.carpeta if carpeta is None else carpeta
        return Archivo(archivo.id, nombre, destino)


def armar(
    *nubes: NubeDeMentira, tmp_path: Path | None = None
) -> tuple[dict[str, Herramienta], list[str]]:
    abiertos: list[str] = []
    herramientas = herramientas_de_la_nube(
        lambda: list(nubes), abiertos.append, lambda: tmp_path or Path("/tmp")
    )
    return {h.nombre: h for h in herramientas}, abiertos


def test_sin_nubes_conectadas_dice_como_conectarlas() -> None:
    h, _ = armar(NubeDeMentira(conectada=False))
    assert "Preferencias → Cuentas" in h["buscar_en_la_nube"].ejecutar(que="contrato")


def test_con_una_sola_no_pregunta_y_con_dos_si() -> None:
    uno = NubeDeMentira()
    h, _ = armar(uno)
    assert "contrato.pdf" in h["buscar_en_la_nube"].ejecutar(que="contrato")
    h, _ = armar(uno, NubeDeMentira("drive", "Google Drive"))
    respuesta = h["buscar_en_la_nube"].ejecutar(que="contrato")
    assert "«¿En el OneDrive o en el Google Drive?»" in respuesta
    assert "OneDrive" in h["buscar_en_la_nube"].ejecutar(que="contrato", servicio="onedrive")


def test_la_nube_sale_del_pedido_no_del_modelo() -> None:
    def servicio(pedido: str, del_modelo: str = "drive") -> str:
        return str(_de_que_nube({"servicio": del_modelo}, normalizar(pedido))["servicio"])

    assert servicio("buscá el contrato en el OneDrive") == "onedrive"
    assert servicio("buscá el contrato en el one drive") == "onedrive"
    assert servicio("buscalo en el Drive") == "drive"
    assert servicio("buscá en google drive el contrato") == "drive"
    assert servicio("buscá el contrato en la nube") == ""  # no la nombra: no se adivina


def test_si_hay_varios_con_ese_nombre_pregunta_cual() -> None:
    nube = NubeDeMentira()
    h, _ = armar(nube)
    respuesta = h["bajar_de_la_nube"].ejecutar(archivo="contrato.pdf")
    assert "Hay varios" in respuesta and "CeCe/Casa/Viejos" in respuesta
    assert nube.hecho == []
    # Con la ruta completa, es uno solo.
    # «Casa/Viejos»: la de adentro de CeCe, que existe.
    assert "Bajé «CeCe/Casa/Viejos/contrato.pdf»" in h["bajar_de_la_nube"].ejecutar(
        archivo="Casa/Viejos/contrato.pdf"
    )


def test_abrir_lleva_al_navegador() -> None:
    h, abiertos = armar(NubeDeMentira())
    h["abrir_de_la_nube"].ejecutar(archivo="Casa/contrato.pdf")
    assert abiertos == ["https://nube/contrato"]


def test_compartir_y_borrar_piden_contrasena_y_subir_no() -> None:
    h, _ = armar(NubeDeMentira())
    assert h["compartir_de_la_nube"].destructiva and h["borrar_de_la_nube"].destructiva
    assert not h["subir_a_la_nube"].destructiva and not h["bajar_de_la_nube"].destructiva
    assert all(herramienta.internet for herramienta in h.values())
    # La frase de la contraseña muestra el archivo que se va a tocar.
    assert (
        h["borrar_de_la_nube"].describir_accion({"archivo": "notas.txt"})
        == "Mandar a la papelera de la nube «CeCe/notas.txt» de OneDrive"
    )
    # Si no existe, ni se pide la contraseña.
    comprobar = h["borrar_de_la_nube"].comprobar
    assert comprobar is not None
    assert "No encontré" in (comprobar(archivo="nada.doc") or "")


def test_compartir_da_el_enlace_y_borrar_avisa_que_se_recupera() -> None:
    nube = NubeDeMentira()
    h, _ = armar(nube)
    assert "https://1drv.ms/abc" in h["compartir_de_la_nube"].ejecutar(archivo="notas.txt")
    assert "papelera de OneDrive" in h["borrar_de_la_nube"].ejecutar(archivo="notas.txt")
    assert nube.hecho == [("enlace", "3"), ("borrar", "3")]


def test_subir_solo_archivos_propios_y_no_ocultos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "notas.txt").write_text("hola")
    (tmp_path / ".ssh").mkdir()
    (tmp_path / ".ssh" / "id_ed25519").write_text("secreto")
    nube = NubeDeMentira()
    h, _ = armar(nube)
    comprobar = h["subir_a_la_nube"].comprobar
    assert comprobar is not None
    assert comprobar(ruta=str(tmp_path / "notas.txt")) is None
    assert "ocultos" in (comprobar(ruta=str(tmp_path / ".ssh" / "id_ed25519")) or "")
    assert "carpeta personal" in (comprobar(ruta="/etc/passwd") or "")
    assert "carpeta" in (comprobar(ruta=str(tmp_path)) or "")


def test_un_error_del_servicio_llega_como_texto() -> None:
    nube = NubeDeMentira()

    def falla(_texto: str) -> list[Archivo]:
        raise SinNube("OneDrive respondió con un error: sin permiso.")

    nube.buscar = falla  # type: ignore[method-assign,assignment]
    h, _ = armar(nube)
    assert (
        h["buscar_en_la_nube"].ejecutar(que="x") == "OneDrive respondió con un error: sin permiso."
    )


def test_si_el_modelo_inventa_la_extension_lo_encuentra_igual() -> None:
    nube = NubeDeMentira()
    nube.archivos.append(Archivo("4", "presupuesto_2026.xlsx", "CeCe/Trabajo"))
    h, _ = armar(nube)
    # Pide «presupuesto.txt»: no está; sin la extensión, hay uno solo.
    assert h["borrar_de_la_nube"].describir_accion({"archivo": "presupuesto.txt"}) == (
        "Mandar a la papelera de la nube «CeCe/Trabajo/presupuesto_2026.xlsx» de OneDrive"
    )


def test_lo_recien_subido_se_encuentra_aunque_la_busqueda_no_lo_vea() -> None:
    """OneDrive tarda más de un minuto en indexar lo nuevo (26/09/2026)."""
    nube = NubeDeMentira()
    nuevo = Archivo("5", "Prueba de Cece.txt", "CeCe")
    nube.listar = lambda carpeta: [nuevo] if carpeta == "CeCe" else []  # type: ignore[method-assign]
    h, _ = armar(nube)
    assert "https://1drv.ms/abc" in h["compartir_de_la_nube"].ejecutar(archivo="Prueba de Cece.txt")


def test_renombrar_conserva_la_extension_y_mover_un_archivo_no_pide_contrasena() -> None:
    nube = NubeDeMentira()
    h, _ = armar(nube)
    renombrar = h["renombrar_en_la_nube"]
    assert "ahora es «CeCe/apuntes.txt»" in renombrar.ejecutar(
        archivo="notas.txt", nombre_nuevo="apuntes"
    )
    assert nube.hecho == [("renombrar", "3→None/apuntes.txt")]
    # Una carpeta entera sí pide la contraseña.
    nube.archivos.append(Archivo("6", "Fotos", "CeCe", es_carpeta=True))
    # Un archivo no pide la contraseña; una carpeta entera, sí (como `mover`).
    assert renombrar.inofensiva_si is not None
    assert renombrar.inofensiva_si(archivo="notas.txt", nombre_nuevo="x", servicio="")
    assert not renombrar.inofensiva_si(archivo="Fotos", carpeta="Casa", servicio="")
    assert renombrar.describir_accion(
        {"archivo": "Casa/contrato.pdf", "carpeta": "Casa/Viejos"}
    ) == ("Mover «CeCe/Casa/contrato.pdf» a «CeCe/Casa/Viejos/contrato.pdf» en OneDrive")
    comprobar = renombrar.comprobar
    assert comprobar is not None
    assert "Falta" in (comprobar(archivo="notas.txt") or "")


# --- La carpeta de Cece (27/09/2026) -------------------------------------------------


def test_lo_que_esta_fuera_de_cece_no_se_toca_sin_la_ruta() -> None:
    nube = NubeDeMentira()
    h, _ = armar(nube)
    respuesta = h["borrar_de_la_nube"].ejecutar(archivo="final.pdf")
    assert "no está en mi carpeta CeCe" in respuesta and "Facultad" in respuesta
    assert nube.hecho == []
    assert "/Facultad/final.pdf" in respuesta  # la ruta tal cual, para pedirlo
    # Con la ruta, sí: se especificó otra cosa.
    assert "papelera" in h["borrar_de_la_nube"].ejecutar(archivo="/Facultad/final.pdf")
    assert nube.hecho == [("borrar", "7")]
    # «/» adelante es desde la raíz: un archivo de la raíz se puede pedir.
    nube.archivos.append(Archivo("8", "suelto.txt", ""))
    assert "no está en mi carpeta CeCe" in h["bajar_de_la_nube"].ejecutar(archivo="suelto.txt")
    assert "Bajé «suelto.txt»" in h["bajar_de_la_nube"].ejecutar(archivo="/suelto.txt")


def test_subir_va_a_cece_y_la_crea_si_falta(tmp_path: Path) -> None:
    nube = NubeDeMentira()
    nube.archivos = [FINAL]  # todavía no hay nada en CeCe
    h, _ = armar(nube)
    respuesta = h["subir_a_la_nube"].ejecutar(ruta=str(tmp_path / "notas.txt"))
    assert nube.creadas == ["CeCe"] and "«CeCe/notas.txt»" in respuesta
    # «A la raíz»: otra cosa.
    h["subir_a_la_nube"].ejecutar(ruta=str(tmp_path / "otra.txt"), carpeta="/")
    assert nube.hecho[-1] == ("subir", str(tmp_path / "otra.txt"))
    assert nube.creadas == ["CeCe"]


def test_ver_y_buscar_miran_cece_salvo_que_pidan_todo() -> None:
    nube = NubeDeMentira()
    h, _ = armar(nube)
    vista = h["ver_carpeta_de_la_nube"].ejecutar()
    assert "la carpeta «CeCe»" in vista and "notas.txt" in vista and "final.pdf" not in vista
    fuera = h["buscar_en_la_nube"].ejecutar(que="final")
    assert "no hay nada" in fuera and "Fuera de esa carpeta hay: final.pdf" in fuera
    assert "final.pdf" in h["buscar_en_la_nube"].ejecutar(que="final", carpeta="/")
    vacia = NubeDeMentira()
    vacia.archivos = [FINAL]
    h, _ = armar(vacia)
    assert "todavía no existe" in h["ver_carpeta_de_la_nube"].ejecutar()


def test_la_carpeta_sale_del_pedido() -> None:
    from ce_ce.core.herramientas.nube import _de_la_carpeta

    def carpeta(pedido: str, del_modelo: str = "") -> str:
        return str(_de_la_carpeta({"carpeta": del_modelo}, normalizar(pedido))["carpeta"])

    assert carpeta("¿qué hay en mi OneDrive?") == ""  # la de Cece
    assert carpeta("buscá el contrato en todo el Drive") == "/"
    assert carpeta("¿qué hay en la raíz del OneDrive?") == "/"
    assert carpeta("¿qué hay en la carpeta Facultad del Drive?", "Facultad") == "Facultad"
    assert carpeta("subí notas.txt al Drive", "Documentos") == ""  # inventada
    # Para mirar sí vale: puede venir de lo que Cece acaba de mostrar.
    mirar = _de_la_carpeta({"carpeta": "Facultad"}, normalizar("bajá final.pdf"), escribe=False)
    assert mirar["carpeta"] == "Facultad"


def test_un_pedido_de_la_nube_no_insiste_con_los_archivos_de_la_computadora() -> None:
    """«Borrá final.pdf del OneDrive» decía «borrá»: el agente insistía con
    `mover_a_papelera` y el modelo borraba un archivo local (27/09/2026)."""
    from ce_ce.core.cerebro.agente import Agente
    from ce_ce.core.cerebro.enrutador import Enrutador
    from ce_ce.core.herramientas.registro import Registro
    from ce_ce.core.herramientas.todas import por_tema
    from ce_ce.core.seguridad.guardian import Guardian

    temas = por_tema(None, None, abrir=lambda _u: None, nubes=lambda: [NubeDeMentira()])
    agente = Agente(
        None,  # type: ignore[arg-type]  # no se le pregunta nada
        Registro(),
        Guardian(None, lambda _e: False),  # type: ignore[arg-type]
        enrutador=Enrutador(temas),
    )
    assert agente.acciones_pedidas("Borrá final.pdf del OneDrive") == {"borrar_de_la_nube"}
    assert "mover_a_papelera" in agente.acciones_pedidas("Borrá notas.txt de Descargas")
