"""Mandar mails por Gmail: la herramienta (core/herramientas/mensajes.py) y el
cliente (sysint/gmail.py), con servicios de mentira."""

from __future__ import annotations

import base64
import email
import email.policy
import time
from pathlib import Path
from typing import Any

from ce_ce.core.cerebro.normalizar import normalizar
from ce_ce.core.herramientas.base import Herramienta
from ce_ce.core.herramientas.mensajes import Persona, herramientas_de_mensajes
from ce_ce.core.herramientas.nube import SinNube
from ce_ce.core.memoria import Memoria
from ce_ce.sysint import oauth
from ce_ce.sysint.gmail import GmailDeGoogle
from ce_ce.sysint.google import PERMISOS, CuentaDeGoogle


class Google:
    """Google de mentira: contesta por método y por un pedazo de la dirección."""

    def __init__(self, respuestas: dict[tuple[str, str], tuple[int, Any]]) -> None:
        self.respuestas = respuestas
        self.pedidos: list[tuple[str, str, dict[str, Any]]] = []

    def __call__(self, metodo: str, url: str, **kw: Any) -> tuple[int, Any]:
        self.pedidos.append((metodo, url, kw))
        for (m, parte), respuesta in self.respuestas.items():
            if m == metodo and parte in url:
                return respuesta
        return 404, {"error": {"message": "no"}}


def cuenta(tmp_path: Path, google: Google, permisos: str = " ".join(PERMISOS)) -> CuentaDeGoogle:
    archivo = tmp_path / "google.json"
    oauth.guardar(
        archivo,
        {"access_token": "a", "vence": time.time() + 3600, "cuenta": "x", "scope": permisos},
    )
    return CuentaDeGoogle(pedir=google, archivo=lambda: archivo)


class GmailDeMentira:
    def __init__(self, falta: str | None = None) -> None:
        self._falta = falta
        self.lista = [
            Persona("Lucía Pérez", ("lucia.perez@example.com",)),
            Persona("Ana García", ("ana.garcia@example.com",)),
            Persona("Ana López", ("ana.lopez@example.com", "ana@trabajo.example.com")),
        ]
        self.mandados: list[tuple[str, str, str, str]] = []

    def falta(self) -> str | None:
        return self._falta

    def personas(self) -> list[Persona]:
        return list(self.lista)

    def mandar(self, nombre: str, direccion: str, asunto: str, texto: str) -> None:
        self.mandados.append((nombre, direccion, asunto, texto))


def herramientas(
    correo: Any, memoria: Memoria | None = None, abiertas: list[str] | None = None
) -> dict[str, Herramienta]:
    abrir = abiertas.append if abiertas is not None else lambda _d: None
    return {h.nombre: h for h in herramientas_de_mensajes(abrir, memoria, correo)}


def pedir(h: Herramienta, dicho: str, **argumentos: Any) -> str:
    """Como el agente: ajustar con lo dicho, comprobar y, si se puede, ejecutar."""
    assert h.ajustar is not None
    argumentos = h.ajustar(argumentos, normalizar(dicho))
    assert h.comprobar is not None
    return h.comprobar(**argumentos) or h.ejecutar(**argumentos)


def test_manda_a_un_contacto_de_google_con_la_contrasena() -> None:
    gmail = GmailDeMentira()
    h = herramientas(gmail)["mandar_mail"]
    assert h.destructiva and h.internet  # pide la contraseña y sale a internet
    dicho = "Mandale un mail a Lucía diciendo que llego tarde"
    frase = h.describir_accion({"para": "Lucía", "asunto": "Llego tarde", "texto": "Hola"})
    assert "Lucía Pérez <lucia.perez@example.com>" in frase and "«Hola»" in frase
    respuesta = pedir(h, dicho, para="Lucía", asunto="Llego tarde", texto="Hola, llego tarde.")
    assert gmail.mandados == [
        ("Lucía Pérez", "lucia.perez@example.com", "Llego tarde", "Hola, llego tarde.")
    ]
    assert "mandé" in respuesta and "Enviados" in respuesta


def test_la_agenda_de_cece_manda_sobre_google(tmp_path: Path) -> None:
    memoria = Memoria(tmp_path / "m.db")
    memoria.guardar_contacto("Lucía", mail="lu@casa.example.com")
    gmail = GmailDeMentira()
    pedir(herramientas(gmail, memoria)["mandar_mail"], "mandale un mail a lucia",
          para="Lucía", asunto="a", texto="b")  # fmt: skip
    assert gmail.mandados[0][1] == "lu@casa.example.com"


def test_con_dos_que_se_llaman_igual_pregunta() -> None:
    gmail = GmailDeMentira()
    respuesta = pedir(herramientas(gmail)["mandar_mail"], "mandale un mail a ana",
                      para="Ana", asunto="a", texto="b")  # fmt: skip
    assert not gmail.mandados
    assert "Ana García (ana.garcia@example.com)" in respuesta and "Ana López" in respuesta
    # Con el apellido, una sola.
    pedir(herramientas(gmail)["mandar_mail"], "a ana lopez", para="Ana López",
          asunto="a", texto="b")  # fmt: skip
    assert gmail.mandados[0][1] == "ana.lopez@example.com"  # la principal


def test_sin_el_mail_no_manda_y_pide_la_direccion() -> None:
    gmail = GmailDeMentira()
    respuesta = pedir(herramientas(gmail)["mandar_mail"], "mandale un mail a pedro",
                      para="Pedro", asunto="a", texto="b")  # fmt: skip
    assert not gmail.mandados and "No tengo el mail de Pedro" in respuesta


def test_nunca_manda_a_una_direccion_inventada() -> None:
    gmail = GmailDeMentira()
    h = herramientas(gmail)["mandar_mail"]
    respuesta = pedir(h, "mandale un mail a pedro", para="pedro@gmail.com", asunto="a", texto="b")
    assert not gmail.mandados and "Nunca inventes" in respuesta
    # La que dijo el usuario, sí; también dictada.
    pedir(h, "mandale un mail a pedro@gmail.com", para="pedro@gmail.com", asunto="a", texto="b")
    pedir(h, "a juan punto perez arroba gmail punto com", para="juan.perez@gmail.com",
          asunto="a", texto="b")  # fmt: skip
    # Y la de un contacto, aunque no la haya dicho.
    pedir(h, "a lucia", para="lucia.perez@example.com", asunto="a", texto="b")
    assert [m[1] for m in gmail.mandados] == [
        "pedro@gmail.com", "juan.perez@gmail.com", "lucia.perez@example.com"
    ]  # fmt: skip


def test_sin_permiso_no_pide_la_contrasena_y_ofrece_dejarlo_escrito() -> None:
    gmail = GmailDeMentira(falta="Cece todavía no tiene permiso para mandar mails con Gmail.")
    h = herramientas(gmail)["mandar_mail"]
    assert h.comprobar is not None
    problema = h.comprobar(para="Lucía", asunto="a", texto="b")
    assert problema is not None and "redactar_mail" in problema


def test_con_gmail_mandar_y_dejar_escrito_se_piden_distinto() -> None:
    h = herramientas(GmailDeMentira())
    mandar, redactar = h["mandar_mail"], h["redactar_mail"]
    for pedido in ("mandale un mail a ana", "escribile un correo a juan", "manda un gmail a x"):
        assert mandar.la_piden(normalizar(pedido)) and not redactar.la_piden(normalizar(pedido))
    for pedido in ("dejame escrito un mail para ana", "haceme un borrador de mail"):
        assert redactar.la_piden(normalizar(pedido)) and not mandar.la_piden(normalizar(pedido))
    # Sin Gmail, como antes: «mandale un mail» lo deja escrito.
    sin = {x.nombre: x for x in herramientas_de_mensajes(lambda _d: None)}
    assert "mandar_mail" not in sin
    assert sin["redactar_mail"].la_piden(normalizar("mandale un mail a ana"))


def test_dejar_escrito_busca_el_mail_en_los_contactos_de_google() -> None:
    abiertas: list[str] = []
    redactar = herramientas(GmailDeMentira(), abiertas=abiertas)["redactar_mail"]
    redactar.ejecutar(asunto="Hola", texto="Qué tal", para="Lucía")
    assert "to=lucia.perez%40example.com" in abiertas[0]


def test_gmail_manda_el_mensaje_bien_armado(tmp_path: Path) -> None:
    google = Google({("POST", "/messages/send"): (200, {"id": "m1"})})
    GmailDeGoogle(cuenta(tmp_path, google)).mandar(
        "Lucía Pérez", "lucia@example.com", "¿Llegás?", "Hola, ¿cómo va?"
    )
    metodo, url, kw = google.pedidos[-1]
    assert metodo == "POST" and url.endswith("/gmail/v1/users/me/messages/send")
    crudo = base64.urlsafe_b64decode(kw["json_"]["raw"])
    mensaje = email.message_from_bytes(crudo, policy=email.policy.default)
    assert mensaje["To"] == "Lucía Pérez <lucia@example.com>"
    assert mensaje["Subject"] == "¿Llegás?" and "From" not in mensaje
    assert mensaje.get_content().strip() == "Hola, ¿cómo va?"


def test_los_contactos_de_google(tmp_path: Path) -> None:
    google = Google(
        {
            ("GET", "pageToken=p2"): (200, {"connections": [
                {"names": [{"displayName": "Beto"}], "emailAddresses": [
                    {"value": "beto@example.com"}]}]}),
            ("GET", "/people/me/connections"): (200, {"connections": [
                {"names": [{"displayName": "Lucía Pérez"}], "emailAddresses": [
                    {"value": "lu@otro.example.com"},
                    {"value": "lucia@example.com", "metadata": {"primary": True}}]},
                {"names": [{"displayName": "Sin mail"}]},
            ], "nextPageToken": "p2"}),
            ("GET", "/otherContacts"): (200, {"otherContacts": [
                {"emailAddresses": [{"value": "tienda@example.com"}]}]}),
        }
    )  # fmt: skip
    gmail = GmailDeGoogle(cuenta(tmp_path, google))
    personas = gmail.personas()
    assert personas == [
        Persona("Lucía Pérez", ("lucia@example.com", "lu@otro.example.com")),
        Persona("Beto", ("beto@example.com",)),
        Persona("tienda", ("tienda@example.com",)),
    ]
    # Las páginas se siguen (hasta un tope) y la lista queda un rato en memoria.
    paginas = [u for _m, u, _k in google.pedidos if "/connections" in u]
    assert len(paginas) == 2 and "pageToken=p2" in paginas[1]
    antes = len(google.pedidos)
    gmail.personas()
    assert len(google.pedidos) == antes


def test_sin_permiso_de_contactos_no_los_pide(tmp_path: Path) -> None:
    google = Google({})
    permisos = " ".join(p for p in PERMISOS if "contacts" not in p)
    assert GmailDeGoogle(cuenta(tmp_path, google, permisos)).personas() == []
    assert not google.pedidos


def test_la_api_de_contactos_sin_habilitar_se_explica(tmp_path: Path) -> None:
    ingles = (
        "People API has not been used in project 1 before or it is disabled. Enable it by "
        "visiting https://console.developers.google.com/apis/api/people.googleapis.com/overview"
        "?project=1 then retry."
    )
    google = Google({("GET", "/people/me/connections"): (403, {"error": {"message": ingles}})})
    h = herramientas(GmailDeGoogle(cuenta(tmp_path, google)))["mandar_mail"]
    respuesta = pedir(h, "mandale un mail a lucia", para="Lucía", asunto="a", texto="b")
    assert "no está habilitada" in respuesta and "people.googleapis.com" in respuesta
    try:
        GmailDeGoogle(cuenta(tmp_path, google)).personas()
    except SinNube:
        pass
    else:
        raise AssertionError("tenía que avisar")
