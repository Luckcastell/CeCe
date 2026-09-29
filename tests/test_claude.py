"""Claude como cerebro, sin Claude: un `claude` de mentira que habla el mismo
protocolo (stream-json por stdin y stdout, herramientas por MCP) y nunca sale
de la máquina ni gasta del plan de nadie."""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path
from typing import Any

import pytest

from ce_ce.core.cerebro import claude
from ce_ce.core.cerebro.agente import Agente
from ce_ce.core.cerebro.claude import AgenteConClaude, Cuenta
from ce_ce.core.cerebro.mensajes import LlamadaHerramienta, Mensaje, Respuesta
from ce_ce.core.herramientas.base import Herramienta, Parametro
from ce_ce.core.herramientas.registro import Registro
from ce_ce.core.seguridad.guardian import Autorizacion, Guardian, PedidoConfirmacion

# Contesta según lo que diga el último renglón del pedido:
#   «herramienta» → pide `anotar` por MCP y cuenta el resultado;
#   «agotado» → el plan se terminó; «extra» → empezaría a usar crédito extra;
#   cualquier otra cosa → «Respuesta a: …».
# Anota cada pedido en CECE_FALSO_LOG, para ver qué le llegó.
FALSO = r"""
import json, os, sys, urllib.request

args = sys.argv[1:]
config = json.load(open(args[args.index("--mcp-config") + 1]))["mcpServers"]["cece"]
bitacora = open(os.environ["CECE_FALSO_LOG"], "a")
json.dump({"args": args, "env": sorted(k for k in os.environ if "ANTHROPIC" in k)}, bitacora)
bitacora.write("\n")
bitacora.flush()

def emitir(evento):
    print(json.dumps(evento), flush=True)

def texto(t):
    emitir({"type": "stream_event", "event": {"type": "content_block_delta",
            "delta": {"type": "text_delta", "text": t}}})

def uso(**extra):
    info = {"status": "allowed", "resetsAt": 4102444800, "isUsingOverage": False,
            "unifiedWindows": {"five_hour": {"utilization": 0.25},
                               "seven_day": {"utilization": 0.5}}}
    info.update(extra)
    emitir({"type": "rate_limit_event", "rate_limit_info": info})

def herramienta(nombre, argumentos):
    cuerpo = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                         "params": {"name": nombre, "arguments": argumentos}}).encode()
    pedido = urllib.request.Request(config["url"], data=cuerpo, headers={
        **config["headers"], "Content-Type": "application/json"})
    with urllib.request.urlopen(pedido) as r:
        return json.load(r)["result"]["content"][0]["text"]

for linea in sys.stdin:
    contenido = json.loads(linea)["message"]["content"]
    json.dump({"pedido": contenido}, bitacora)
    bitacora.write("\n")
    bitacora.flush()
    ultimo = contenido.splitlines()[-1]
    if "agotado" in ultimo:
        uso(status="rejected")
        emitir({"type": "result", "is_error": True, "result": "limit reached"})
        continue
    if "extra" in ultimo:
        uso(isUsingOverage=True)
        texto("esto no se tendría que ver")
        emitir({"type": "result", "is_error": False, "result": ""})
        continue
    uso()
    if "varias" in ultimo:
        # Como Claude Code: el mensaje con las llamadas llega entero antes de
        # que las pida por MCP, de a una.
        datos = ["rojo", "verde", "azul"]
        emitir({"type": "stream_event", "event": {"type": "message_start"}})
        for i, dato in enumerate(datos):
            emitir({"type": "stream_event", "event": {"type": "content_block_start", "index": i,
                    "content_block": {"type": "tool_use", "name": "mcp__cece__anotar"}}})
            argumentos = json.dumps({"dato": dato})
            for pedazo in (argumentos[:5], argumentos[5:]):
                emitir({"type": "stream_event", "event": {"type": "content_block_delta",
                        "index": i, "delta": {"type": "input_json_delta",
                                              "partial_json": pedazo}}})
        emitir({"type": "stream_event", "event": {"type": "message_stop"}})
        resultados = [herramienta("anotar", {"dato": d}) for d in datos]
        texto(" ".join(resultados))
    elif "herramienta" in ultimo:
        texto("Anoto. ")
        resultado = herramienta("anotar", {"dato": "verde"})
        texto(f"Hecho: {resultado}")
    else:
        texto(f"Respuesta a: {ultimo}")
    emitir({"type": "result", "is_error": False, "result": "fin"})
"""


class Local:
    """El modelo local de mentira: contesta siempre lo mismo."""

    def __init__(self) -> None:
        self.recibido: list[list[Mensaje]] = []

    def responder(self, mensajes: Any, _herramientas: Any, al_escribir: Any) -> Respuesta:
        self.recibido.append(list(mensajes))
        al_escribir("Soy el local.")
        return Respuesta("Soy el local.")


class Confirmador:
    def __init__(self, respuesta: str | None) -> None:
        self.respuesta = respuesta
        self.pedidos: list[str] = []

    def pedir_pin(self, pedido: PedidoConfirmacion) -> str | None:
        self.pedidos.append(pedido.accion)
        return self.respuesta


class Oyente:
    def __init__(self) -> None:
        self.texto: list[str] = []
        self.acciones: list[tuple[str, Autorizacion, str]] = []
        self.avisos: list[str] = []

    def al_escribir(self, fragmento: str) -> None:
        self.texto.append(fragmento)

    def al_usar_herramienta(
        self, nombre: str, accion: str, autorizacion: Autorizacion, resultado: str, error: str = ""
    ) -> None:
        self.acciones.append((nombre, autorizacion, resultado))

    def al_avisar(self, texto: str) -> None:
        self.avisos.append(texto)


def armar(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    destructiva: bool = False,
    pin: str | None = "2020",
    cuenta: Cuenta | None = None,
) -> tuple[AgenteConClaude, Local, list[str], Confirmador]:
    falso = tmp_path / "claude"
    falso.write_text(f"#!{sys.executable}\n{FALSO}", encoding="utf-8")
    falso.chmod(falso.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("CECE_FALSO_LOG", str(tmp_path / "bitacora.jsonl"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "no-tiene-que-llegar")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "datos"))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    anotados: list[str] = []

    def anotar(dato: str) -> str:
        anotados.append(dato)
        return f"Anotado «{dato}»."

    herramienta = Herramienta(
        nombre="anotar",
        descripcion="Anota un dato.",
        ejecutar=anotar,
        parametros=(Parametro("dato", "string", "El dato."),),
        destructiva=destructiva,
        describir=lambda dato: f"Anotar {dato}",
    )
    confirmador = Confirmador(pin)
    local = Local()
    agente = Agente(local, Registro([herramienta]), Guardian(confirmador, lambda e: e == "2020", 1))
    cerebro = AgenteConClaude(
        agente,
        usar=True,
        revisar=lambda: cuenta or Cuenta(True, plan="max"),
        ejecutable=str(falso),
    )
    return cerebro, local, anotados, confirmador


def bitacora(tmp_path: Path) -> list[dict[str, Any]]:
    lineas = (tmp_path / "bitacora.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(linea) for linea in lineas]


def test_contesta_claude_y_usa_la_herramienta_de_cece(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cerebro, local, anotados, _ = armar(tmp_path, monkeypatch)
    oyente = Oyente()
    try:
        respuesta = cerebro.enviar("usá la herramienta", oyente)
    finally:
        cerebro.cerrar()
    # Como el agente local: devuelve lo último; lo escrito antes ya se mostró.
    assert respuesta == "Hecho: Anotado «verde»."
    assert "".join(oyente.texto) == "Anoto. Hecho: Anotado «verde»."
    assert anotados == ["verde"]
    assert oyente.acciones[0][:2] == ("anotar", Autorizacion.NO_HACE_FALTA)
    assert not local.recibido  # el local no trabajó
    assert cerebro.uso.decir() == "25 % de las 5 horas, 50 % de la semana"
    # La memoria es la del agente local: se guarda con la charla.
    roles = [m.rol for m in cerebro.memoria()]
    assert roles == ["user", "assistant", "tool", "assistant"]
    assert cerebro.memoria()[1].llamadas == (LlamadaHerramienta("anotar", {"dato": "verde"}),)


def test_la_accion_destructiva_pide_la_contrasena_igual(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cerebro, _, anotados, confirmador = armar(tmp_path, monkeypatch, destructiva=True, pin=None)
    oyente = Oyente()
    try:
        cerebro.enviar("usá la herramienta", oyente)
    finally:
        cerebro.cerrar()
    assert confirmador.pedidos == ["Anotar verde"]
    assert anotados == []  # cancelada: no se hizo
    assert oyente.acciones[0][1] is Autorizacion.CANCELADA


def test_nunca_le_llega_una_clave_de_api_ni_las_herramientas_propias(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cerebro, *_ = armar(tmp_path, monkeypatch)
    try:
        cerebro.enviar("hola", Oyente())
    finally:
        cerebro.cerrar()
    arranque = bitacora(tmp_path)[0]
    assert arranque["env"] == []  # sin ANTHROPIC_API_KEY: nada que cobre aparte
    args = arranque["args"]
    assert args[args.index("--tools") + 1] == ""  # ninguna de Claude Code
    assert args[args.index("--allowedTools") + 1] == "mcp__cece"
    assert "--no-session-persistence" in args
    # El token del MCP va en un archivo, no en la línea de comandos (`ps`).
    assert not any("Bearer" in a for a in args)


def test_el_mcp_rechaza_sin_el_token(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.error
    import urllib.request

    cerebro, *_ = armar(tmp_path, monkeypatch)
    try:
        cerebro.enviar("hola", Oyente())
        assert cerebro._servidor is not None  # noqa: SLF001
        puerto = cerebro._servidor.server_address[1]  # noqa: SLF001
        cuerpo = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode()
        pedido = urllib.request.Request(f"http://127.0.0.1:{puerto}/mcp", data=cuerpo)
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(pedido, timeout=5)  # noqa: S310
        assert error.value.code == 401
    finally:
        cerebro.cerrar()


def test_lo_que_claude_no_vio_le_llega_como_contexto(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cerebro, *_ = armar(tmp_path, monkeypatch)
    try:
        cerebro.enviar("primero", Oyente())
        # Contesta el local (Claude apagado un momento): Claude no lo vio.
        cerebro.usar = False
        cerebro.enviar("mi perro se llama Toto", Oyente())
        cerebro.usar = True
        cerebro.enviar("segundo", Oyente())
    finally:
        cerebro.cerrar()
    pedidos = [e["pedido"] for e in bitacora(tmp_path) if "pedido" in e]
    assert pedidos[0] == "primero"
    assert "Usuario: mi perro se llama Toto" in pedidos[1]
    assert "Cece: Soy el local." in pedidos[1]
    assert "Usuario: primero" not in pedidos[1]  # eso ya lo vio
    assert pedidos[1].endswith("segundo")


def test_con_el_plan_agotado_contesta_el_local_y_avisa_una_vez(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cerebro, local, *_ = armar(tmp_path, monkeypatch)
    oyente = Oyente()
    try:
        assert cerebro.enviar("agotado", oyente) == "Soy el local."
        # Hasta que se renueve, ni se intenta: contesta el local sin avisar de nuevo.
        assert cerebro.enviar("otra cosa", oyente) == "Soy el local."
    finally:
        cerebro.cerrar()
    assert len(oyente.avisos) == 1 and "plan" in oyente.avisos[0]
    assert len(local.recibido) == 2
    assert not cerebro.activo
    assert len([e for e in bitacora(tmp_path) if "pedido" in e]) == 1


def test_si_empezaria_a_cobrar_credito_extra_se_corta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cerebro, local, *_ = armar(tmp_path, monkeypatch)
    oyente = Oyente()
    try:
        assert cerebro.enviar("extra", oyente) == "Soy el local."
    finally:
        cerebro.cerrar()
    assert "esto no se tendría que ver" not in "".join(oyente.texto)
    assert "crédito extra" in oyente.avisos[0]


def test_sin_plan_pro_ni_max_no_arranca_y_contesta_el_local(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sin_plan = Cuenta(False, "Claude Code está conectado con una clave de API.")
    cerebro, local, *_ = armar(tmp_path, monkeypatch, cuenta=sin_plan)
    oyente = Oyente()
    try:
        assert cerebro.enviar("hola", oyente) == "Soy el local."
    finally:
        cerebro.cerrar()
    assert "clave de API" in oyente.avisos[0]
    assert not (tmp_path / "bitacora.jsonl").exists()  # ni se abrió


def test_apagado_ni_lo_abre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cerebro, local, *_ = armar(tmp_path, monkeypatch)
    cerebro.usar = False
    assert cerebro.enviar("hola", Oyente()) == "Soy el local."
    cerebro.cerrar()
    assert not (tmp_path / "bitacora.jsonl").exists()


# --- Las piezas sueltas ---------------------------------------------------------------


def test_la_cuenta_tiene_que_ser_de_claude_ai_con_pro_o_max() -> None:
    assert claude.cuenta_de(
        {"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": "max"}
    ).lista
    assert claude.cuenta_de(
        {"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": "pro"}
    ).lista
    assert not claude.cuenta_de({"loggedIn": False}).lista
    con_clave = claude.cuenta_de({"loggedIn": True, "authMethod": "api_key"})
    assert not con_clave.lista and "se cobra aparte" in con_clave.motivo
    assert not claude.cuenta_de(
        {"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": "free"}
    ).lista


def test_el_entorno_no_lleva_nada_que_cobre_aparte(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("CLAUDE_CODE_USE_BEDROCK", "1")
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "x")
    entorno = claude.entorno()
    assert not any(k.startswith(("ANTHROPIC", "CLAUDE", "AWS_BEARER")) for k in entorno)
    assert entorno["PATH"] == os.environ["PATH"]


def test_el_uso_del_plan() -> None:
    uso = claude.uso_de(
        {"rate_limit_info": {"status": "rejected", "resetsAt": 100, "isUsingOverage": False,
                             "unifiedWindows": {"five_hour": {"utilization": 1.0}}}}
    )  # fmt: skip
    assert uso.rechazado and uso.renueva == 100 and uso.decir() == "100 % de las 5 horas"


def test_el_contexto_resume_lo_hablado() -> None:
    texto = claude.contexto_de(
        [
            Mensaje("user", "subí el volumen"),
            Mensaje("assistant", "", llamadas=(LlamadaHerramienta("volumen", {"nivel": 70}),)),
            Mensaje("tool", "Listo: " + "x" * 1000, herramienta="volumen"),
            Mensaje("user", "[Aviso del programa, no del usuario] llamala"),
            Mensaje("assistant", "Listo."),
        ]
    )
    assert texto.splitlines()[0] == "Usuario: subí el volumen"
    assert 'Cece usó volumen {"nivel": 70}' in texto
    assert "Aviso del programa" not in texto
    assert len(texto) < 600  # el resultado largo, recortado


def test_varias_acciones_de_claude_se_autorizan_juntas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cerebro, _, anotados, confirmador = armar(tmp_path, monkeypatch, destructiva=True)
    respuestas = ["3", "2020"]
    pedidos: list[PedidoConfirmacion] = []

    def pedir_pin(pedido: PedidoConfirmacion) -> str | None:
        pedidos.append(pedido)
        return respuestas.pop(0)

    confirmador.pedir_pin = pedir_pin  # type: ignore[method-assign]
    oyente = Oyente()
    try:
        cerebro.enviar("anotá varias", oyente)
    finally:
        cerebro.cerrar()
    eleccion, clave = pedidos
    assert eleccion.elegir == (1, 3)
    assert clave.acciones == ("Anotar rojo", "Anotar verde", "Anotar azul")
    assert anotados == ["rojo", "verde", "azul"]
    assert [a for _n, a, _r in oyente.acciones] == [Autorizacion.CONCEDIDA] * 3
