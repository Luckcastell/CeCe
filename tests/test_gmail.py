"""Mandar mails por Gmail: la herramienta (core/herramientas/mensajes.py) y el
cliente (sysint/gmail.py), con servicios de mentira."""

from __future__ import annotations

import base64
import email
import email.policy
import time
from datetime import datetime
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
    def __init__(self, falta: str | None = None, falta_edicion: str | None = None) -> None:
        self._falta = falta
        self._falta_edicion = falta_edicion
        self.lista = [
            Persona("Lucía Pérez", ("lucia.perez@example.com",), ("+54 9 11 2345-6789",),
                    "people/lucia"),
            Persona("Ana García", ("ana.garcia@example.com",), ("011 15 3333-4444",),
                    "people/ana1"),
            Persona("Ana López", ("ana.lopez@example.com", "ana@trabajo.example.com"),
                    ("+5491155556666",), "people/ana2"),
            Persona("Plomero", telefonos=("+5491177778888",), recurso="people/plomero"),
        ]  # fmt: skip
        self.mandados: list[tuple[str, str, str, str]] = []
        self.cambios: list[tuple[Any, ...]] = []

    def falta(self) -> str | None:
        return self._falta

    def falta_edicion(self) -> str | None:
        return self._falta_edicion

    def conectado(self) -> bool:
        return True

    def agendar(self, nombre: str, telefonos: tuple[str, ...], mails: tuple[str, ...]) -> None:
        self.cambios.append(("agendar", nombre, telefonos, mails))

    def modificar(
        self,
        recurso: str,
        nombre: str | None = None,
        telefonos: tuple[str, ...] | None = None,
        mails: tuple[str, ...] | None = None,
    ) -> None:
        self.cambios.append(("modificar", recurso, nombre, telefonos, mails))

    def borrar(self, recurso: str) -> None:
        self.cambios.append(("borrar", recurso))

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
    problema = h.comprobar(**argumentos) if h.comprobar is not None else None
    return problema or h.ejecutar(**argumentos)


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
                {"emailAddresses": [{"value": "tienda@example.com"}]},
                {"names": [{"displayName": "Plomero"}], "phoneNumbers": [
                    {"value": "011 15 7777-8888"},
                    {"value": "11 4444-5555", "canonicalForm": "+541144445555",
                     "metadata": {"primary": True}}]}]}),
        }
    )  # fmt: skip
    gmail = GmailDeGoogle(cuenta(tmp_path, google))
    personas = gmail.personas()
    assert personas == [
        Persona("Lucía Pérez", ("lucia@example.com", "lu@otro.example.com")),
        Persona("Beto", ("beto@example.com",)),
        Persona("tienda", ("tienda@example.com",)),
        Persona("Plomero", (), ("+541144445555", "011 15 7777-8888")),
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


def test_los_telefonos_como_se_agendan() -> None:
    from ce_ce.core.herramientas.mensajes import normalizar_telefono

    esperado = "5491123456789"
    for numero in ("+54 9 11 2345-6789", "011 15 2345-6789", "11 15 2345 6789",
                   "0054 11 2345 6789", "+54 11 2345 6789", "11 2345 6789"):  # fmt: skip
        assert normalizar_telefono(numero) == esperado, numero
    assert normalizar_telefono("0351 15 555 1234") == "5493515551234"  # Córdoba
    assert normalizar_telefono("+34 612 34 56 78") == "34612345678"  # de afuera, igual


def test_whatsapp_abre_el_chat_de_un_contacto_de_google() -> None:
    abiertas: list[str] = []
    h = herramientas(GmailDeMentira(), abiertas=abiertas)["redactar_whatsapp"]
    respuesta = h.ejecutar(texto="Hola", contacto="Lucía")
    assert "phone=5491123456789" in abiertas[-1] and "Lucía Pérez" in respuesta
    h.ejecutar(texto="Hola", contacto="el plomero")
    assert "phone=5491177778888" in abiertas[-1]
    # Dos Anas: no abre nada y pregunta, con el final de cada número.
    antes = len(abiertas)
    respuesta = h.ejecutar(texto="Hola", contacto="Ana")
    assert len(abiertas) == antes
    assert "Ana García (termina en 4444)" in respuesta and "(termina en 6666)" in respuesta


def test_la_agenda_de_cece_manda_tambien_en_whatsapp(tmp_path: Path) -> None:
    memoria = Memoria(tmp_path / "m.db")
    memoria.guardar_contacto("Lucía", telefono="5491100001111")
    abiertas: list[str] = []
    herramientas(GmailDeMentira(), memoria, abiertas)["redactar_whatsapp"].ejecutar(
        texto="Hola", contacto="Lucía"
    )
    assert "phone=5491100001111" in abiertas[-1]


def test_buscar_un_contacto() -> None:
    h = herramientas(GmailDeMentira())["buscar_contacto"]
    assert not h.destructiva and h.internet
    respuesta = h.ejecutar(nombre="Lucía")
    assert "tel. +54 9 11 2345-6789" in respuesta and "lucia.perez@example.com" in respuesta
    assert "Ana García" in h.ejecutar(nombre="Ana") and "Ana López" in h.ejecutar(nombre="Ana")
    assert "No encontré" in h.ejecutar(nombre="Pedro")
    assert h.la_piden(normalizar("¿Cuál es el número de Lucía?"))
    assert h.la_piden(normalizar("pasame el celular de Ana"))
    assert not h.la_piden(normalizar("mandale un mail a Ana"))


def test_tengo_a_alguien_busca_en_google_no_solo_en_la_agenda_de_cece(tmp_path: Path) -> None:
    """qwen3:4b miraba sólo la agenda de Cece y decía «no lo tenés» (28/09/2026)."""
    h = herramientas(GmailDeMentira(), Memoria(tmp_path / "m.db"))
    assert h["buscar_contacto"].la_piden(normalizar("¿Tengo a Lucía Pérez en mis contactos?"))
    assert h["buscar_contacto"].la_piden(normalizar("buscá a Lucía en mis contactos"))
    assert not h["buscar_contacto"].la_piden(normalizar("guardá a Juan en mis contactos"))
    # Con Google no hay ver_contactos (sólo la agenda de Cece): listar_contactos mira todo.
    assert "ver_contactos" not in h and "listar_contactos" in h


def test_busca_por_palabras_sueltas_comienzos_y_errores_de_tipeo() -> None:
    """«Ro» y «Gise del club de lectura» no encontraban a «Ro, Club de lectura»
    ni a «Gise, Club de lectura»: la coma quedaba pegada (28/09/2026)."""
    from ce_ce.core.herramientas.mensajes import buscar_persona

    gente = [
        Persona("Ro, Club de lectura", telefonos=("+5491100000001",)),
        Persona("Rochi", telefonos=("+5491100000002",)),
        Persona("Gise, Club de lectura", telefonos=("+5491100000003",)),
        Persona("Gisela Torres", telefonos=("+5491100000004",)),
        Persona("Lucía Pérez", telefonos=("+5491100000005",)),
    ]

    def nombres(buscado: str) -> list[str]:
        return [p.nombre for p in buscar_persona(gente, buscado, "telefonos")]

    assert nombres("Ro") == ["Ro, Club de lectura"]  # la palabra entera gana a «Rochi»
    assert nombres("Ro del club de lectura") == ["Ro, Club de lectura"]
    assert nombres("Gise del club de lectura") == ["Gise, Club de lectura"]
    assert nombres("la Gise del club") == ["Gise, Club de lectura"]
    assert nombres("club de lectura") == ["Ro, Club de lectura", "Gise, Club de lectura"]
    # Si no hay palabra entera: comienzos («Roc» → Rochi) y errores de tipeo.
    assert nombres("Roc") == ["Rochi"]
    assert nombres("Lucia Peres") == ["Lucía Pérez"]
    assert nombres("Gis") == ["Gise, Club de lectura", "Gisela Torres"]  # pregunta
    assert nombres("Pedro") == []


def test_listar_y_contar_los_contactos(tmp_path: Path) -> None:
    """«Haceme un listado de los mails, con el nombre si también tienen
    teléfono» (28/09/2026): antes, Cece decía que no podía."""
    memoria = Memoria(tmp_path / "m.db")
    memoria.guardar_contacto("Tía Marta", telefono="5491100009999")
    abiertas: list[str] = []
    h = {
        x.nombre: x
        for x in herramientas_de_mensajes(
            abiertas.append, memoria, GmailDeMentira(), documentos=lambda: tmp_path / "Docs",
            reloj=lambda: datetime(2026, 9, 28, 15, 30),
        )
    }["listar_contactos"]  # fmt: skip
    assert not h.destructiva and h.internet
    los_dos = h.ejecutar(tienen="los_dos")
    assert los_dos.startswith("3 contactos con mail y teléfono:")
    assert "- Ana García — mail: ana.garcia@example.com; teléfono: 011 15 3333-4444" in los_dos
    assert "Plomero" not in los_dos and "Tía Marta" not in los_dos
    assert "Tía Marta" in h.ejecutar(tienen="telefono_sin_mail")  # la agenda de Cece también
    assert h.ejecutar(tienen="mail", contar=True).startswith("Hay 3 contactos con mail")
    assert "Ana García" in h.ejecutar(nombre="ana") and "Lucía" not in h.ejecutar(nombre="ana")
    assert "«tienen» es uno de" in h.ejecutar(tienen="fax")
    assert not abiertas  # pocos: en la charla

    # Muchos (o si pide una planilla): un .csv nuevo en Documentos, abierto.
    respuesta = h.ejecutar(tienen="telefono", planilla=True)
    ruta = Path(abiertas[-1])
    assert ruta.parent == tmp_path / "Docs" and ruta.suffix == ".csv" and str(ruta) in respuesta
    assert "no los enumeres" in respuesta
    filas = ruta.read_text(encoding="utf-8").splitlines()
    assert filas[0] == "Nombre,Mails,Teléfonos" and len(filas) == 1 + 5
    h.ejecutar(tienen="telefono", planilla=True)  # la misma hora: no pisa la anterior
    assert Path(abiertas[-1]) != ruta and ruta.exists()


def test_cuantos_y_planilla_salen_del_pedido() -> None:
    h = herramientas(GmailDeMentira())["listar_contactos"]
    assert h.ajustar is not None
    assert h.ajustar({}, normalizar("¿Cuántos contactos tengo con mail?")) == {
        "contar": True, "planilla": False,
    }  # fmt: skip
    assert h.ajustar({}, normalizar("pasame en una planilla los contactos")) == {"planilla": True}
    assert h.ajustar({}, normalizar("haceme un listado de cuántos mails tengo")) == {
        "planilla": False
    }
    # La planilla, sólo si la pidió, aunque el modelo la pida (29/09/2026).
    listado = normalizar("hazme un listado de todos los mails")
    assert h.ajustar({"planilla": True}, listado) == {"planilla": False}
    assert h.la_piden(normalizar("¿cuántos contactos tengo?"))
    assert h.la_piden(normalizar("listame los contactos que tienen mail"))
    assert h.la_piden(normalizar("hazme un listado de todos los mails que tengo registrados"))


# Agendar, cambiar y borrar contactos de Google (28/09/2026).


def test_agendar_en_google_sin_contrasena_y_sin_datos_inventados() -> None:
    gmail = GmailDeMentira()
    h = herramientas(gmail)["guardar_contacto"]
    assert not h.destructiva and h.internet
    dicho = "agendá a Juan Gómez, su número es 011 15 2345-6789 y su mail juan@example.com"
    respuesta = pedir(h, dicho, nombre="Juan Gómez", telefono="11 2345 6789",
                      mail="juan@example.com")  # fmt: skip
    assert gmail.cambios == [("agendar", "Juan Gómez", ("+5491123456789",), ("juan@example.com",))]
    assert "agendé" in respuesta and "Google" in respuesta
    # Un número que no dijo, no.
    respuesta = pedir(h, "agendá a Pedro", nombre="Pedro", telefono="11 5555 1234")
    assert len(gmail.cambios) == 1 and "no dijo" in respuesta
    # Si ya existe, no se duplica: se ofrece cambiarlo.
    respuesta = pedir(h, "agendá a Lucía Pérez, 11 9999 8888", nombre="Lucía Pérez",
                      telefono="11 9999 8888")  # fmt: skip
    assert len(gmail.cambios) == 1 and "modificar_contacto" in respuesta


def test_sin_permiso_de_edicion_guarda_en_la_agenda_de_cece(tmp_path: Path) -> None:
    memoria = Memoria(tmp_path / "m.db")
    gmail = GmailDeMentira(falta_edicion="Falta permiso: tocá Reconectar.")
    h = herramientas(gmail, memoria)["guardar_contacto"]
    respuesta = pedir(h, "guardá el número de Juan: 11 2345 6789", nombre="Juan",
                      telefono="11 2345 6789")  # fmt: skip
    assert not gmail.cambios and memoria.contacto("Juan") is not None
    assert "Reconectar" in respuesta
    # Y cambiar un contacto de Google no llega a pedir la contraseña.
    m = herramientas(gmail, memoria)["modificar_contacto"]
    assert m.comprobar is not None
    assert "Reconectar" in (m.comprobar(nombre="Lucía", mail="lu@example.com") or "")


def test_cambiar_un_contacto_con_la_contrasena_y_a_la_vista() -> None:
    gmail = GmailDeMentira()
    h = herramientas(gmail)["modificar_contacto"]
    assert h.destructiva and h.internet
    dicho = "cambiale el número a Lucía, el nuevo es 11 9999 8888"
    argumentos = {"nombre": "Lucía", "telefono": "11 9999 8888"}
    assert h.ajustar is not None
    frase = h.describir_accion(h.ajustar(argumentos, normalizar(dicho)))
    assert "Lucía Pérez" in frase and "+54 9 11 2345-6789 → +5491199998888" in frase
    respuesta = pedir(h, dicho, **argumentos)
    assert gmail.cambios == [("modificar", "people/lucia", None, ("+5491199998888",), None)]
    assert "Listo" in respuesta


def ultimo(gmail: GmailDeMentira) -> tuple[Any, ...]:
    return gmail.cambios[-1]


def test_sumar_quitar_y_renombrar() -> None:
    gmail = GmailDeMentira()
    h = herramientas(gmail)["modificar_contacto"]
    pedir(h, "agregale otro mail a Lucía: lu@casa.example.com", nombre="Lucía",
          mail="lu@casa.example.com")  # fmt: skip
    assert ultimo(gmail) == (
        "modificar", "people/lucia", None, None,
        ("lucia.perez@example.com", "lu@casa.example.com"),
    )  # fmt: skip
    # El plomero no tiene mail: no hay nada que sacarle.
    assert "nada que cambiar" in pedir(h, "sacale el mail al plomero", nombre="plomero")
    assert len(gmail.cambios) == 1
    pedir(h, "sacale el teléfono a Lucía", nombre="Lucía")
    assert ultimo(gmail) == ("modificar", "people/lucia", None, (), None)
    pedir(h, "a Ana López sacale el que termina en 6666", nombre="Ana López", quitar="6666")
    assert ultimo(gmail) == ("modificar", "people/ana2", None, (), None)
    pedir(h, "cambiale el nombre a Plomero por Plomero Raúl", nombre="Plomero",
          nuevo_nombre="Plomero Raúl")  # fmt: skip
    assert ultimo(gmail) == ("modificar", "people/plomero", "Plomero Raúl", None, None)


def con_otro_contacto() -> GmailDeMentira:
    """Con un «otro contacto»: se ve, pero no se cambia ni se borra."""
    gmail = GmailDeMentira()
    gmail.lista.append(Persona("Tienda", ("tienda@example.com",)))
    return gmail


def test_cambiar_no_inventa_ni_elige_solo() -> None:
    gmail = con_otro_contacto()
    h = herramientas(gmail)["modificar_contacto"]
    assert "no dijo" in pedir(h, "cambiale el mail a Lucía", nombre="Lucía", mail="x@example.com")
    respuesta = pedir(h, "cambiale el número a Ana: 11 1111 2222", nombre="Ana",
                      telefono="11 1111 2222")  # fmt: skip
    assert "¿A cuál Ana?" in respuesta
    respuesta = pedir(h, "cambiale el mail a Tienda: t@example.com", nombre="Tienda",
                      mail="t@example.com")  # fmt: skip
    assert "otros contactos" in respuesta
    assert "nada que cambiar" in pedir(h, "cambiá a Lucía", nombre="Lucía")
    assert not gmail.cambios


def test_borrar_de_google_o_de_la_agenda_de_cece(tmp_path: Path) -> None:
    memoria = Memoria(tmp_path / "m.db")
    memoria.guardar_contacto("Lucía", mail="lu@casa.example.com")
    memoria.guardar_contacto("Beto", telefono="5491100001111")
    gmail = con_otro_contacto()
    h = herramientas(gmail, memoria)["borrar_contacto"]
    assert h.destructiva and h.comprobar is not None
    # Sólo en Google.
    frase = h.describir_accion({"nombre": "plomero"})
    assert "contactos de Google a Plomero (tel. +5491177778888)" in frase
    assert h.comprobar(nombre="plomero") is None
    assert "borré" in h.ejecutar(nombre="plomero")
    assert gmail.cambios == [("borrar", "people/plomero")]
    # Sólo en la agenda de Cece.
    h.ejecutar(nombre="Beto")
    assert memoria.contacto("Beto") is None and len(gmail.cambios) == 1
    # En los dos: pregunta, y después hace lo que dijo.
    assert "¿Lo borro de la agenda de Cece, de Google o de los dos?" in (
        h.comprobar(nombre="Lucía") or ""
    )
    h.ejecutar(nombre="Lucía", de="google")
    assert gmail.cambios[-1] == ("borrar", "people/lucia") and memoria.contacto("Lucía")
    # Dos Anas, un «otro contacto» y alguien que no está: nada.
    assert "¿A cuál Ana?" in (h.comprobar(nombre="Ana") or "")
    assert "otros contactos" in (h.comprobar(nombre="Tienda") or "")
    assert "No tengo a «Zoe»" in (h.comprobar(nombre="Zoe") or "")


def test_los_disparadores_de_agendar_cambiar_y_borrar() -> None:
    hs = herramientas(GmailDeMentira())

    def cuales(dicho: str) -> set[str]:
        return {n for n, h in hs.items() if h.la_piden(normalizar(dicho))}

    assert cuales("agendá a Juan en mis contactos: 11 2345 6789") == {"guardar_contacto"}
    assert cuales("cambiale el número a Lucía") == {"modificar_contacto"}
    assert cuales("cambiá el mail de Lucía por lu@example.com") == {"modificar_contacto"}
    assert cuales("agregale otro teléfono a Ana López") == {"modificar_contacto"}
    assert cuales("sacale el mail al plomero") == {"modificar_contacto"}
    assert cuales("borrá a Lucía de mis contactos") == {"borrar_contacto"}
    assert cuales("eliminá el contacto de Lucía") == {"borrar_contacto"}
    assert cuales("¿tengo a Lucía en mis contactos?") == {"buscar_contacto"}


def test_google_agenda_cambia_y_borra_con_la_people_api(tmp_path: Path) -> None:
    persona = {
        "resourceName": "people/c1", "etag": "e1",
        "names": [{"displayName": "Lucía"}],
        "phoneNumbers": [{"value": "11 2345-6789", "canonicalForm": "+5491123456789",
                          "type": "mobile", "metadata": {"primary": True}}],
        "emailAddresses": [{"value": "lu@example.com", "type": "home"}],
    }  # fmt: skip
    google = Google(
        {
            ("POST", "people:createContact"): (200, {}),
            ("PATCH", "people/c1:updateContact"): (200, {}),
            ("DELETE", "people/c1:deleteContact"): (200, {}),
            ("GET", "/people/c1?"): (200, persona),
            ("GET", "/people/me/connections"): (200, {"connections": [
                persona, {"resourceName": "people/c2", "names": [{"displayName": "Sólo nombre"}]},
            ]}),
            ("GET", "/otherContacts"): (200, {"otherContacts": [
                {"resourceName": "otherContacts/o1", "emailAddresses": [
                    {"value": "tienda@example.com"}]}]}),
        }
    )  # fmt: skip
    gmail = GmailDeGoogle(cuenta(tmp_path, google))
    personas = gmail.personas()
    assert [(p.nombre, p.recurso) for p in personas] == [
        ("Lucía", "people/c1"),
        ("Sólo nombre", "people/c2"),
        ("tienda", ""),
    ]
    gmail.agendar("Juan", ("+5491100001111",), ())
    _m, _u, kw = google.pedidos[-1]
    assert kw["json_"]["names"] == [{"unstructuredName": "Juan"}]
    assert kw["json_"]["phoneNumbers"] == [{"value": "+5491100001111"}]
    # Lo que queda conserva su tipo; lo nuevo va solo; el nombre no se toca.
    gmail.modificar("people/c1", telefonos=("+5491123456789", "+5491199998888"))
    _m, url, kw = google.pedidos[-1]
    assert url.endswith("updatePersonFields=phoneNumbers") and kw["json_"]["etag"] == "e1"
    assert kw["json_"]["phoneNumbers"] == [
        {"value": "11 2345-6789", "canonicalForm": "+5491123456789", "type": "mobile"},
        {"value": "+5491199998888"},
    ]
    assert "names" not in kw["json_"]
    # Después de cambiar, los contactos se vuelven a pedir.
    antes = len(google.pedidos)
    gmail.personas()
    assert len(google.pedidos) > antes
    gmail.borrar("people/c1")
    assert google.pedidos[-1][:2] == (
        "DELETE",
        "https://people.googleapis.com/v1/people/c1:deleteContact",
    )


def test_con_el_permiso_viejo_de_contactos_se_leen_pero_no_se_editan(tmp_path: Path) -> None:
    from ce_ce.sysint.google import CONTACTOS, CONTACTOS_LECTURA

    permisos = " ".join(p for p in PERMISOS if p != CONTACTOS) + " " + CONTACTOS_LECTURA
    google = Google({
        ("GET", "/people/me/connections"): (200, {"connections": []}),
        ("GET", "/otherContacts"): (200, {"otherContacts": []}),
    })  # fmt: skip
    gmail = GmailDeGoogle(cuenta(tmp_path, google, permisos))
    gmail.personas()
    assert any("/connections" in u for _m, u, _k in google.pedidos)
    assert "Reconectar" in (gmail.falta_edicion() or "")


def test_lo_que_hizo_mal_el_modelo_local() -> None:
    """Visto con qwen3:4b-instruct (28/09/2026)."""
    gmail = GmailDeMentira()
    h = herramientas(gmail)["modificar_contacto"]
    # «Agregale otro mail»: pasó quitar="mail" y no pasó la dirección.
    pedir(h, "agregale a Lucía Pérez otro mail: lu@casa.example.com", nombre="Lucía Pérez",
          sumar=True, quitar="mail")  # fmt: skip
    assert ultimo(gmail) == (
        "modificar", "people/lucia", None, None,
        ("lucia.perez@example.com", "lu@casa.example.com"),
    )  # fmt: skip
    # Un número que ya tiene, escrito de otra forma, no se duplica.
    respuesta = pedir(h, "agregale el 11 2345 6789 a Lucía", nombre="Lucía",
                      telefono="11 2345 6789", sumar=True)  # fmt: skip
    assert "nada que cambiar" in respuesta and len(gmail.cambios) == 1
    # Dos Anas: la pregunta, armada y sin ofertas.
    b = herramientas(gmail)["borrar_contacto"]
    assert b.comprobar is not None
    assert "exactamente esto y nada más: «¿A cuál Ana?" in (b.comprobar(nombre="Ana") or "")


def test_borrar_un_contacto_no_insiste_con_la_papelera() -> None:
    """«Eliminá el contacto de Ana» también dice «eliminá»: el agente insistía
    con `mover_a_papelera` y el modelo mandaba a la papelera un archivo
    inventado (3 de 3, 28/09/2026)."""
    from ce_ce.core.cerebro.agente import Agente
    from ce_ce.core.cerebro.enrutador import Enrutador
    from ce_ce.core.herramientas.registro import Registro
    from ce_ce.core.herramientas.todas import por_tema
    from ce_ce.core.seguridad.guardian import Guardian

    temas = por_tema(None, None, abrir=lambda _u: None, correo=GmailDeMentira())
    agente = Agente(
        None,  # type: ignore[arg-type]  # no se le pregunta nada
        Registro(),
        Guardian(None, lambda _e: False),  # type: ignore[arg-type]
        enrutador=Enrutador(temas),
    )
    assert agente.acciones_pedidas("Eliminá el contacto de Ana") == {"borrar_contacto"}
    assert agente.acciones_pedidas("borrá a Lucía de mis contactos") == {"borrar_contacto"}
    assert "mover_a_papelera" in agente.acciones_pedidas("Borrá notas.txt de Descargas")


def test_listar_solo_la_agenda_de_cece_o_solo_google(tmp_path: Path) -> None:
    """«¿Cuáles contactos tengo únicamente en la agenda de Cece?»: sin forma de
    separarlos, el modelo pidió la terminal para leer la base (29/09/2026)."""
    memoria = Memoria(tmp_path / "m.db")
    memoria.guardar_contacto("Tía Marta", telefono="5491100001111")
    h = herramientas(GmailDeMentira(), memoria)["listar_contactos"]
    dicho = "decime cuáles son los contactos que tengo únicamente en la agenda de Cece"
    assert h.la_piden(normalizar(dicho))
    respuesta = pedir(h, dicho)
    assert respuesta.startswith("1 contactos en la agenda de Cece:") and "Tía Marta" in respuesta
    assert "Lucía" not in respuesta
    solo_google = pedir(h, "listame los contactos que tengo solo en Google")
    assert "Lucía Pérez" in solo_google and "Tía Marta" not in solo_google
    assert "Tía Marta" in pedir(h, "listame todos mis contactos")
    assert pedir(h, "¿cuántos contactos hay en tu agenda?", contar=True) == (
        "Hay 1 contactos en la agenda de Cece."
    )


def test_agendar_en_la_agenda_de_cece_no_es_listar() -> None:
    h = herramientas(GmailDeMentira())
    dicho = normalizar("agendá a Juan en los contactos de la agenda de Cece")
    assert not h["listar_contactos"].la_piden(dicho)
