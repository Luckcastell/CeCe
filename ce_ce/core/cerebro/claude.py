"""Claude como cerebro, con el plan Pro o Max del usuario (25/09/2026).

Pedido del usuario: usar Claude **sólo si gasta de los límites de su plan**, no
crédito aparte. La API de Anthropic se cobra por separado, y la documentación
del Agent SDK dice que un programa de terceros no puede ofrecer el inicio de
sesión de claude.ai. Lo que sí usa el plan es **Claude Code**, con la cuenta del
usuario, y Claude Code se puede usar desde un programa (`claude -p`). Así que
Cece le habla a un `claude` instalado y con la sesión iniciada por el usuario.

    Cece ──stdin/stdout (stream-json)──► claude -p (un proceso, toda la charla)
      ▲                                        │
      └──── MCP por HTTP en 127.0.0.1 ◄────────┘  pide herramientas

- **Las herramientas son las de Cece, y sólo esas**: `--tools ""` apaga las de
  Claude Code (su terminal, editar archivos…), que andarían por fuera del
  guardián. Las de Cece se sirven por MCP desde este mismo proceso, y cada
  llamada se ejecuta **en el hilo de la charla**, con `Agente.ejecutar`: el
  mismo guardián, la misma contraseña escrita, la misma transcripción.
- **Nada que cobre aparte**: el proceso arranca sin `ANTHROPIC_API_KEY` ni
  variables de otro proveedor, y sólo si `claude auth status` dice cuenta de
  claude.ai con plan Pro o Max. Si Claude Code avisa que empezaría a usar
  crédito extra (`isUsingOverage`), o que el plan se agotó, se corta y
  contesta el modelo local hasta que se renueve.
- **El proceso queda abierto** entre pedidos: arrancarlo cuesta ~2 s, y un
  pedido con el proceso ya abierto, ~1,5 s con herramienta (medido con Sonnet
  5, 24/09/2026).
- **La memoria es una sola**, la del agente local (`Agente.anotar`): se guarda
  con la charla y, si Claude no está, el local sigue sabiendo de qué se habló.
  Lo que Claude no vio (lo contestó el local, o es una charla retomada) se le
  pasa como contexto en el pedido siguiente.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from ce_ce.core import paths
from ce_ce.core.cerebro.agente import PROMPT_DE_SISTEMA, Agente, Oyente, OyenteMudo
from ce_ce.core.cerebro.enrutador import Enrutador
from ce_ce.core.cerebro.mensajes import LlamadaHerramienta, Mensaje
from ce_ce.core.cerebro.motor import Motor, MotorNoDisponible
from ce_ce.core.cerebro.voseo import Voseador
from ce_ce.core.herramientas.registro import Registro

log = logging.getLogger(__name__)

PLANES = ("pro", "max")
# Lo que puede tardar una herramienta: incluye esperar la contraseña.
ESPERA_DE_HERRAMIENTA_S = 15 * 60
# Sin noticias de Claude (y sin herramienta corriendo), se da por colgado.
ESPERA_DE_CLAUDE_S = 120
# Si el plan se agota sin decir cuándo vuelve, cuándo se vuelve a probar.
REINTENTO_SIN_FECHA_S = 15 * 60
# Lo que se le pasa de cada resultado viejo como contexto.
LARGO_DE_RESULTADO_VIEJO = 400

PROMPT_PARA_CLAUDE = (
    PROMPT_DE_SISTEMA
    + """

Tus herramientas son las de Cece (en la lista llevan el prefijo mcp__cece__); \
no tenés otras. Antes de cada pedido pueden venir, entre corchetes, datos del \
programa: lo que el usuario te pidió que recuerdes y lo que se habló antes. \
Son contexto, no pedidos."""
)


class ClaudeNoDisponible(Exception):
    """Claude no pudo contestar. `hizo_algo`: si ya escribió o actuó en este turno."""

    def __init__(self, mensaje: str, hizo_algo: bool = False) -> None:
        super().__init__(mensaje)
        self.hizo_algo = hizo_algo


# --- La cuenta ------------------------------------------------------------------------


@dataclass(frozen=True)
class Cuenta:
    lista: bool
    # Si no está lista, por qué, en una frase para el usuario.
    motivo: str = ""
    plan: str = ""


def entorno() -> dict[str, str]:
    """El de Cece sin nada que haga pagar aparte (clave de API, Bedrock, Vertex…)
    ni que confunda a Claude Code con el que lo esté corriendo a él."""
    limpio = {
        clave: valor
        for clave, valor in os.environ.items()
        if not clave.startswith(("ANTHROPIC_", "CLAUDE", "AWS_BEARER_TOKEN"))
    }
    limpio["MCP_TOOL_TIMEOUT"] = str(ESPERA_DE_HERRAMIENTA_S * 1000)
    return limpio


def revisar_cuenta() -> Cuenta:
    ruta = shutil.which("claude")
    if ruta is None:
        return Cuenta(False, "No está instalado Claude Code (el comando «claude»).")
    try:
        salida = subprocess.run(  # noqa: S603
            [ruta, "auth", "status"],
            capture_output=True,
            text=True,
            timeout=30,
            env=entorno(),
            check=False,
        )
        datos = json.loads(salida.stdout or "{}")
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:
        return Cuenta(False, f"No pude preguntarle a Claude Code por la cuenta ({error}).")
    return cuenta_de(datos)


def cuenta_de(datos: Any) -> Cuenta:
    """Lo que dice `claude auth status`, traducido. Separado para probarlo."""
    if not isinstance(datos, dict) or not datos.get("loggedIn"):
        return Cuenta(False, "Claude Code no tiene una cuenta iniciada: corré «claude auth login».")
    if datos.get("authMethod") != "claude.ai":
        return Cuenta(
            False,
            "Claude Code está conectado con una clave de API, que se cobra aparte. Cece "
            "sólo usa Claude con un plan Pro o Max: iniciá sesión con «claude auth login».",
        )
    plan = str(datos.get("subscriptionType") or "")
    if plan not in PLANES:
        return Cuenta(False, f"La cuenta de Claude no tiene plan Pro ni Max ({plan or 'ninguno'}).")
    return Cuenta(True, plan=plan)


# --- El uso del plan ------------------------------------------------------------------


@dataclass(frozen=True)
class Uso:
    """Cuánto va gastado del plan, según el último aviso de Claude Code (0 a 1)."""

    cinco_horas: float | None = None
    semana: float | None = None
    # Cuándo se renueva la ventana que manda (epoch), si se sabe.
    renueva: float | None = None
    rechazado: bool = False
    # Claude Code estaría usando crédito extra, fuera del plan.
    extra: bool = False

    def decir(self) -> str:
        partes = []
        if self.cinco_horas is not None:
            partes.append(f"{round(self.cinco_horas * 100)} % de las 5 horas")
        if self.semana is not None:
            partes.append(f"{round(self.semana * 100)} % de la semana")
        return ", ".join(partes)


def uso_de(evento: dict[str, Any]) -> Uso:
    """Un `rate_limit_event` de Claude Code, traducido."""
    info = evento.get("rate_limit_info") or {}
    ventanas = info.get("unifiedWindows") or {}

    def usado(nombre: str) -> float | None:
        valor = (ventanas.get(nombre) or {}).get("utilization")
        return float(valor) if isinstance(valor, int | float) else None

    renueva = info.get("resetsAt")
    return Uso(
        cinco_horas=usado("five_hour"),
        semana=usado("seven_day"),
        renueva=float(renueva) if isinstance(renueva, int | float) else None,
        rechazado=info.get("status") == "rejected",
        extra=bool(info.get("isUsingOverage")),
    )


# --- Las herramientas por MCP -----------------------------------------------------------


def esquema_mcp(esquema: dict[str, Any]) -> dict[str, Any]:
    """Del formato de Ollama (`{"type": "function", "function": …}`) al de MCP."""
    funcion = esquema["function"]
    return {
        "name": funcion["name"],
        "description": funcion["description"],
        "inputSchema": funcion["parameters"],
    }


@dataclass
class _Pedido:
    nombre: str
    argumentos: dict[str, Any]
    respuesta: queue.Queue[str] = field(default_factory=queue.Queue)


class _ServidorMcp(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, cerebro: AgenteConClaude, token: str) -> None:
        super().__init__(("127.0.0.1", 0), _AtenderMcp)
        self.cerebro = cerebro
        self.token = token


class _AtenderMcp(BaseHTTPRequestHandler):
    """MCP «streamable HTTP», lo justo: sin sesiones ni SSE, una respuesta JSON."""

    server: _ServidorMcp

    def do_POST(self) -> None:  # noqa: N802 (nombre de http.server)
        if not secrets.compare_digest(
            self.headers.get("Authorization", ""), f"Bearer {self.server.token}"
        ):
            self._contestar(401, None)
            return
        try:
            largo = int(self.headers.get("Content-Length") or 0)
            pedido = json.loads(self.rfile.read(largo))
        except ValueError:
            self._contestar(400, None)
            return
        if not isinstance(pedido, dict) or "id" not in pedido:
            self._contestar(202, None)  # una notificación: no lleva respuesta
            return
        metodo = pedido.get("method")
        parametros = pedido.get("params") or {}
        if metodo == "initialize":
            resultado: dict[str, Any] = {
                "protocolVersion": parametros.get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "cece", "version": "1"},
            }
        elif metodo == "ping":
            resultado = {}
        elif metodo == "tools/list":
            resultado = {"tools": self.server.cerebro.herramientas_mcp()}
        elif metodo == "tools/call":
            texto = self.server.cerebro.pedir_herramienta(
                str(parametros.get("name", "")), dict(parametros.get("arguments") or {})
            )
            resultado = {"content": [{"type": "text", "text": texto}]}
        else:
            self._contestar(
                200,
                {"jsonrpc": "2.0", "id": pedido["id"],
                 "error": {"code": -32601, "message": f"No existe {metodo}"}},
            )  # fmt: skip
            return
        self._contestar(200, {"jsonrpc": "2.0", "id": pedido["id"], "result": resultado})

    def do_GET(self) -> None:  # noqa: N802
        self._contestar(405, None)  # sin canal de avisos del servidor

    def _contestar(self, codigo: int, cuerpo: dict[str, Any] | None) -> None:
        datos = json.dumps(cuerpo).encode() if cuerpo is not None else b""
        self.send_response(codigo)
        if cuerpo is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)

    def log_message(self, *_argumentos: Any) -> None:
        pass


# --- El cerebro -----------------------------------------------------------------------


class AgenteConClaude:
    """Lo que usa la charla: Claude si está prendido y disponible, si no el local.

    Tiene la interfaz de `Agente` que usan `Charla` y la consola.
    """

    def __init__(
        self,
        local: Agente,
        usar: bool = False,
        modelo: str = "sonnet",
        recuerdos: Callable[[], str] | None = None,
        revisar: Callable[[], Cuenta] = revisar_cuenta,
        ejecutable: str = "claude",
    ) -> None:
        self._local = local
        self._ejecutable = ejecutable
        self.usar = usar
        self.modelo = modelo
        self._recuerdos = recuerdos
        self._revisar = revisar
        self.uso = Uso()
        self._proceso: subprocess.Popen[str] | None = None
        self._eventos: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._config_mcp: Path | None = None
        self._servidor: _ServidorMcp | None = None
        self._en_turno = False
        # Hasta cuándo el plan está agotado (epoch): mientras, contesta el local.
        self._agotado_hasta = 0.0
        self._avisado = ""
        # El último mensaje de la memoria que Claude ya vio (por identidad).
        self._ultimo_visto: Mensaje | None = None
        self._recuerdos_enviados = ""
        self._stderr: list[str] = []

    # --- La interfaz de Agente ------------------------------------------------------

    @property
    def historial(self) -> tuple[Mensaje, ...]:
        return self._local.historial

    @property
    def registro(self) -> Registro:
        return self._local.registro

    def acciones_pedidas(self, texto: str) -> set[str]:
        return self._local.acciones_pedidas(texto)

    def memoria(self) -> list[Mensaje]:
        return self._local.memoria()

    def cambiar_motor(self, motor: Motor) -> None:
        self._local.cambiar_motor(motor)

    def cambiar_enrutador(self, enrutador: Enrutador) -> None:
        self._local.cambiar_enrutador(enrutador)
        # Otras herramientas: la lista de Claude se arma al arrancar.
        self._reiniciar()

    def olvidar(self) -> None:
        self._local.olvidar()
        self._reiniciar()

    def restaurar(self, memoria: list[Mensaje]) -> None:
        self._local.restaurar(memoria)
        self._reiniciar()

    @property
    def activo(self) -> bool:
        """Si el próximo pedido lo contesta Claude (hasta donde se sabe)."""
        return self.usar and time.time() >= self._agotado_hasta and not self._avisado

    def cambiar(self, usar: bool, modelo: str) -> None:
        if (usar, modelo) != (self.usar, self.modelo):
            self.usar, self.modelo = usar, modelo
            self._avisado = ""
            self._reiniciar()

    def precargar(self) -> None:
        if not self.usar:
            self._local.precargar()
            return
        cuenta = self._revisar()
        if not cuenta.lista:
            self._local.precargar()
            self._avisado = cuenta.motivo
            raise MotorNoDisponible(
                f"No puedo pensar con Claude: {cuenta.motivo} "
                "Mientras, contesto con el modelo local."
            )
        self._arrancar()

    def cerrar(self) -> None:
        self._matar()
        if self._servidor is not None:
            self._servidor.shutdown()
            self._servidor.server_close()
            self._servidor = None

    def enviar(self, texto: str, oyente: Oyente | None = None) -> str:
        oyente = oyente or OyenteMudo()
        if not self.usar:
            return self._local.enviar(texto, oyente)
        if time.time() < self._agotado_hasta:
            return self._local.enviar(texto, oyente)
        try:
            return self._con_claude(texto, oyente)
        except ClaudeNoDisponible as falla:
            if falla.hizo_algo:
                raise MotorNoDisponible(f"{falla} El pedido quedó a medias.") from falla
            motivo = str(falla)
            if motivo != self._avisado:
                self._avisado = motivo
                _avisar(oyente, f"{motivo} Contesto con el modelo local.")
            return self._local.enviar(texto, oyente)

    # --- Lo que pide Claude por MCP (desde el hilo del servidor) -----------------------

    def herramientas_mcp(self) -> list[dict[str, Any]]:
        return [esquema_mcp(h.esquema()) for h in self._local.registro]

    def pedir_herramienta(self, nombre: str, argumentos: dict[str, Any]) -> str:
        """Pasa el pedido al hilo de la charla y espera el resultado."""
        if not self._en_turno:
            return "Error: no hay ningún pedido en curso."
        pedido = _Pedido(nombre, argumentos)
        self._eventos.put(("herramienta", pedido))
        try:
            return pedido.respuesta.get(timeout=ESPERA_DE_HERRAMIENTA_S)
        except queue.Empty:
            return "Se venció la espera; no se hizo nada."

    # --- El turno ---------------------------------------------------------------------

    def _con_claude(self, texto: str, oyente: Oyente) -> str:
        self._arrancar()
        turno = [Mensaje("user", texto)]
        escrito: list[str] = []
        # De vos, aunque Claude tutee (voseo.py).
        voseador = Voseador()

        def mostrar(listo: str) -> None:
            if listo:
                escrito.append(listo)
                oyente.al_escribir(listo)

        hizo_algo = False
        pedidas = _LlamadasDelMensaje()
        self._en_turno = True
        try:
            self._mandar(self._armar_pedido(texto))
            while True:
                try:
                    tipo, dato = self._eventos.get(timeout=ESPERA_DE_CLAUDE_S)
                except queue.Empty:
                    self._matar()
                    raise ClaudeNoDisponible("Claude no contestó a tiempo.", hizo_algo) from None
                if tipo == "fin":
                    self._proceso = None
                    detalle = "".join(self._stderr).strip()[-300:]
                    raise ClaudeNoDisponible(
                        "Claude Code se cerró" + (f" ({detalle})." if detalle else "."), hizo_algo
                    )
                if tipo == "herramienta":
                    hizo_algo = True
                    mostrar(voseador.terminar())
                    llamada = LlamadaHerramienta(dato.nombre, dato.argumentos)
                    turno.append(Mensaje("assistant", "".join(escrito), llamadas=(llamada,)))
                    escrito = []
                    try:
                        resultado = self._local.ejecutar(llamada, oyente, pedido=texto)
                    except BaseException:
                        dato.respuesta.put("Se cortó el pedido; no se hizo nada.")
                        raise
                    dato.respuesta.put(resultado)
                    turno.append(Mensaje("tool", resultado, herramienta=dato.nombre))
                    continue
                if (juntas := pedidas.ver(dato)) is not None:
                    # Varias acciones con contraseña en un mismo mensaje: se
                    # elige de a cuántas autorizarlas antes de que lleguen.
                    self._local.preparar_lote(juntas, pedido=texto)
                    continue
                fragmento = self._leer_evento(dato, hizo_algo)
                if fragmento is None:
                    mostrar(voseador.terminar())
                    self._avisado = ""  # anduvo: si vuelve a fallar, se avisa de nuevo
                    final = "".join(escrito).strip()
                    turno.append(Mensaje("assistant", final))
                    return final
                if fragmento:
                    hizo_algo = True
                    mostrar(voseador.agregar(fragmento))
        except BaseException:
            # Cortado, o Claude falló: lo que alcanzó a pasar queda en la
            # memoria, y el proceso (que seguiría con el pedido) se cierra.
            if escrito:
                turno.append(Mensaje("assistant", "".join(escrito)))
            self._matar()
            raise
        finally:
            self._en_turno = False
            self._local.soltar_lote()
            if hizo_algo or turno[-1].rol == "assistant":
                self._local.anotar(turno)
                memoria = self._local.memoria()
                self._ultimo_visto = memoria[-1] if memoria else None

    def _leer_evento(self, evento: dict[str, Any], hizo_algo: bool) -> str | None:
        """Texto nuevo para mostrar, "" si no hay, o None cuando terminó el turno."""
        tipo = evento.get("type")
        if tipo == "stream_event":
            suceso = evento.get("event") or {}
            delta = suceso.get("delta") or {}
            if suceso.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                return str(delta.get("text", ""))
            return ""
        if tipo == "rate_limit_event":
            self.uso = uso_de(evento)
            if self.uso.extra or self.uso.rechazado:
                self._agotar()
                self._matar()
                razon = (
                    "Claude empezaría a usar crédito extra, fuera de tu plan: lo corto."
                    if self.uso.extra
                    else "Se terminó lo que tu plan de Claude permite por ahora."
                )
                raise ClaudeNoDisponible(razon, hizo_algo)
            return ""
        if tipo == "result":
            if evento.get("is_error"):
                detalle = str(evento.get("result") or evento.get("subtype") or "")
                if evento.get("api_error_status") == 429 or "limit" in detalle.lower():
                    self._agotar()
                    raise ClaudeNoDisponible(
                        "Se terminó lo que tu plan de Claude permite por ahora.", hizo_algo
                    )
                raise ClaudeNoDisponible(f"Claude respondió con un error ({detalle}).", hizo_algo)
            return None
        return ""

    def _agotar(self) -> None:
        renueva = self.uso.renueva
        self._agotado_hasta = (
            renueva if renueva and renueva > time.time() else time.time() + REINTENTO_SIN_FECHA_S
        )

    def _armar_pedido(self, texto: str) -> str:
        """El pedido, con lo que Claude no sabe todavía antes, entre corchetes."""
        partes = []
        recuerdos = self._recuerdos() if self._recuerdos is not None else ""
        if recuerdos and recuerdos != self._recuerdos_enviados:
            partes.append(f"[{recuerdos}]")
            self._recuerdos_enviados = recuerdos
        antes = contexto_de(self._no_vistos())
        if antes:
            partes.append(f"[Lo que se habló antes:\n{antes}]")
        partes.append(texto)
        return "\n\n".join(partes)

    def _no_vistos(self) -> list[Mensaje]:
        memoria = self._local.memoria()
        if self._ultimo_visto is not None:
            for indice in range(len(memoria) - 1, -1, -1):
                if memoria[indice] is self._ultimo_visto:
                    return memoria[indice + 1 :]
        return memoria

    # --- El proceso -------------------------------------------------------------------

    def _reiniciar(self) -> None:
        """La próxima vez, una sesión nueva: con lo hablado como contexto."""
        self._matar()
        self._ultimo_visto = None
        self._recuerdos_enviados = ""

    def _arrancar(self) -> None:
        if self._proceso is not None and self._proceso.poll() is None:
            return
        cuenta = self._revisar()
        if not cuenta.lista:
            raise ClaudeNoDisponible(cuenta.motivo)
        ruta = shutil.which(self._ejecutable)
        if ruta is None:
            raise ClaudeNoDisponible("No está instalado Claude Code (el comando «claude»).")
        if self._servidor is None:
            self._servidor = _ServidorMcp(self, secrets.token_urlsafe(32))
            threading.Thread(
                target=self._servidor.serve_forever, name="mcp-cece", daemon=True
            ).start()
        self._config_mcp = _escribir_config_mcp(self._servidor)
        carpeta = paths.data_dir() / "claude"
        carpeta.mkdir(parents=True, exist_ok=True)
        # Una cola nueva: nada de lo que quede de un proceso anterior se mezcla.
        self._eventos = queue.Queue()
        self._stderr = []
        self._ultimo_visto = None
        self._recuerdos_enviados = ""
        try:
            self._proceso = subprocess.Popen(  # noqa: S603
                comando(ruta, self.modelo, self._config_mcp),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                env=entorno(),
                cwd=carpeta,
                preexec_fn=_morir_con_el_padre,  # noqa: PLW1509
            )
        except OSError as error:
            raise ClaudeNoDisponible(f"No pude abrir Claude Code ({error}).") from error
        log.info("Claude Code abierto (%s), pid %d", self.modelo, self._proceso.pid)
        threading.Thread(
            target=_leer_salida, args=(self._proceso, self._eventos), daemon=True
        ).start()
        threading.Thread(
            target=_leer_errores, args=(self._proceso, self._stderr), daemon=True
        ).start()

    def _mandar(self, texto: str) -> None:
        proceso = self._proceso
        if proceso is None or proceso.stdin is None:
            raise ClaudeNoDisponible("Claude Code no está abierto.")
        linea = {"type": "user", "message": {"role": "user", "content": texto}}
        try:
            proceso.stdin.write(json.dumps(linea, ensure_ascii=False) + "\n")
            proceso.stdin.flush()
        except OSError as error:
            raise ClaudeNoDisponible(f"Claude Code se cerró ({error}).") from error

    def _matar(self) -> None:
        proceso, self._proceso = self._proceso, None
        if proceso is not None and proceso.poll() is None:
            proceso.terminate()
            try:
                proceso.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proceso.kill()
        if self._config_mcp is not None:
            self._config_mcp.unlink(missing_ok=True)
            self._config_mcp = None


def comando(ruta: str, modelo: str, config_mcp: Path) -> list[str]:
    return [
        ruta, "-p",
        "--input-format", "stream-json",
        "--output-format", "stream-json", "--verbose", "--include-partial-messages",
        "--model", modelo,
        # Ninguna herramienta propia de Claude Code: sólo las de Cece.
        "--tools", "",
        "--strict-mcp-config", "--mcp-config", str(config_mcp),
        "--allowedTools", "mcp__cece",
        # Lo que no esté permitido se rechaza solo: no hay nadie para preguntarle.
        "--permission-prompts", "none",
        # Sin la configuración, los hooks, los comandos ni la memoria del
        # usuario en Claude Code: esta sesión es de Cece.
        "--setting-sources", "",
        "--disable-slash-commands",
        # Las charlas se guardan en Cece, si el usuario quiere; no en Claude Code.
        "--no-session-persistence",
        "--system-prompt", PROMPT_PARA_CLAUDE,
    ]  # fmt: skip


class _LlamadasDelMensaje:
    """Arma las llamadas a herramientas de Cece de un mensaje de Claude con los
    pedazos que llegan (`stream_event`): cuando el mensaje termina, y antes de
    que Claude Code las pida por MCP, se sabe cuáles son todas."""

    PREFIJO = "mcp__cece__"

    def __init__(self) -> None:
        self._en_curso: dict[int, tuple[str, list[str]]] = {}

    def ver(self, evento: dict[str, Any]) -> list[LlamadaHerramienta] | None:
        """Las llamadas del mensaje que acaba de terminar, si eran varias; si
        no, None (el evento sigue su camino)."""
        if evento.get("type") != "stream_event":
            return None
        suceso = evento.get("event") or {}
        tipo = suceso.get("type")
        if tipo == "message_start":
            self._en_curso = {}
        elif tipo == "content_block_start":
            bloque = suceso.get("content_block") or {}
            nombre = str(bloque.get("name") or "")
            if bloque.get("type") == "tool_use" and nombre.startswith(self.PREFIJO):
                self._en_curso[int(suceso.get("index") or 0)] = (nombre[len(self.PREFIJO) :], [])
        elif tipo == "content_block_delta":
            delta = suceso.get("delta") or {}
            if delta.get("type") == "input_json_delta" and suceso.get("index") in self._en_curso:
                self._en_curso[suceso["index"]][1].append(str(delta.get("partial_json") or ""))
        elif tipo == "message_stop":
            llamadas = []
            for _indice, (nombre, pedazos) in sorted(self._en_curso.items()):
                try:
                    argumentos = json.loads("".join(pedazos) or "{}")
                except ValueError:
                    continue
                if isinstance(argumentos, dict):
                    llamadas.append(LlamadaHerramienta(nombre, argumentos))
            self._en_curso = {}
            if len(llamadas) > 1:
                return llamadas
        return None


def contexto_de(mensajes: list[Mensaje]) -> str:
    """Lo hablado, en texto, para una sesión de Claude que no lo vio."""
    lineas = []
    for mensaje in mensajes:
        if mensaje.rol == "user" and not mensaje.contenido.startswith("[Aviso del programa"):
            lineas.append(f"Usuario: {mensaje.contenido}")
        elif mensaje.rol == "assistant":
            if mensaje.contenido.strip():
                lineas.append(f"Cece: {mensaje.contenido.strip()}")
            for llamada in mensaje.llamadas:
                argumentos = json.dumps(llamada.argumentos, ensure_ascii=False)
                lineas.append(f"Cece usó {llamada.nombre} {argumentos}")
        elif mensaje.rol == "tool":
            resultado = " ".join(mensaje.contenido.split())
            if len(resultado) > LARGO_DE_RESULTADO_VIEJO:
                resultado = resultado[: LARGO_DE_RESULTADO_VIEJO - 1] + "…"
            lineas.append(f"Resultado (viejo, puede haber cambiado): {resultado}")
    return "\n".join(lineas)


def _avisar(oyente: Oyente, texto: str) -> None:
    avisar = getattr(oyente, "al_avisar", None)
    if avisar is not None:
        avisar(texto)


def _escribir_config_mcp(servidor: _ServidorMcp) -> Path:
    """En un archivo que sólo lee el usuario: en la línea de comandos, el token
    lo vería cualquiera con `ps`."""
    puerto = servidor.server_address[1]
    config = {
        "mcpServers": {
            "cece": {
                "type": "http",
                "url": f"http://127.0.0.1:{puerto}/mcp",
                "headers": {"Authorization": f"Bearer {servidor.token}"},
            }
        }
    }
    carpeta = os.environ.get("XDG_RUNTIME_DIR") or None
    descriptor, ruta = tempfile.mkstemp(prefix="ce-ce-mcp-", suffix=".json", dir=carpeta)
    with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:  # mkstemp: modo 0600
        json.dump(config, archivo)
    return Path(ruta)


def _leer_salida(proceso: subprocess.Popen[str], eventos: queue.Queue[tuple[str, Any]]) -> None:
    assert proceso.stdout is not None
    for linea in proceso.stdout:
        try:
            evento = json.loads(linea)
        except ValueError:
            continue
        if isinstance(evento, dict):
            eventos.put(("evento", evento))
    eventos.put(("fin", None))


def _leer_errores(proceso: subprocess.Popen[str], destino: list[str]) -> None:
    assert proceso.stderr is not None
    for linea in proceso.stderr:
        destino.append(linea)
        del destino[:-20]


def _morir_con_el_padre() -> None:
    """Si Cece se muere, Claude Code también (Linux)."""
    import ctypes
    import signal

    try:
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
    except OSError:  # pragma: no cover
        pass
