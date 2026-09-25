"""Motor local con Ollama, por su API HTTP en la propia máquina.

Sin dependencias: la API es JSON por HTTP y la respuesta llega como una línea
JSON por fragmento, así que alcanza con `urllib`. La conversión de mensajes y la
lectura de cada línea son funciones sueltas para poder probarlas sin Ollama.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from typing import Any

from ce_ce.core.cerebro.mensajes import LlamadaHerramienta, Mensaje, Respuesta
from ce_ce.core.cerebro.motor import MotorNoDisponible

log = logging.getLogger(__name__)

# La primera respuesta incluye cargar el modelo en memoria: en CPU puede tardar.
_ESPERA_SEGUNDOS = 600
# Cuánto se queda el modelo cargado después de la última pregunta. El valor de
# Ollama (cinco minutos) obliga a recargarlo seguido en una charla con pausas.
_MANTENER_CARGADO = "30m"


def modelos_instalados(direccion: str) -> list[str]:
    """Los modelos que tiene Ollama, para elegir en Preferencias → Cerebro."""
    try:
        with urllib.request.urlopen(f"{direccion}/api/tags", timeout=5) as respuesta:  # noqa: S310
            datos = json.load(respuesta)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
        raise MotorNoDisponible(
            f"Ollama no responde en {direccion}. ¿Está instalado y andando?"
        ) from error
    return sorted(str(m.get("name", "")) for m in datos.get("models", []) if m.get("name"))


def a_formato_ollama(mensajes: Sequence[Mensaje]) -> list[dict[str, Any]]:
    convertidos: list[dict[str, Any]] = []
    for mensaje in mensajes:
        convertido: dict[str, Any] = {"role": mensaje.rol, "content": mensaje.contenido}
        if mensaje.llamadas:
            convertido["tool_calls"] = [
                {"function": {"name": ll.nombre, "arguments": ll.argumentos}}
                for ll in mensaje.llamadas
            ]
        if mensaje.herramienta:
            convertido["tool_name"] = mensaje.herramienta
        convertidos.append(convertido)
    return convertidos


_CIERRE_RAZONAMIENTO = "</think>"
_APERTURA_RAZONAMIENTO = "<think>"


def quitar_razonamiento(texto: str) -> str:
    """Lo que queda después del último `</think>`, si lo hay.

    Algunos modelos (el `qwen3:4b` de Ollama desde la versión 2507, por ejemplo)
    razonan siempre, ignoran `think: false`, y como su plantilla no abre la
    etiqueta, Ollama no lo separa: llega todo mezclado en el contenido.
    """
    if _CIERRE_RAZONAMIENTO in texto:
        texto = texto.rsplit(_CIERRE_RAZONAMIENTO, 1)[1]
    elif texto.lstrip().startswith(_APERTURA_RAZONAMIENTO):
        # Abrió y nunca cerró: todo fue razonamiento.
        return ""
    return texto.lstrip()


class FiltroDeRazonamiento:
    """Retiene el texto de un modelo que razona hasta ver `</think>`.

    Con un modelo que no razona deja pasar cada fragmento en el acto. Con uno
    que sí, se pierde el streaming de lo que viene antes del cierre (que es
    justamente lo que no hay que mostrar) y, si nunca cierra, se entrega todo al
    final.
    """

    def __init__(self, retener: bool, al_escribir: Callable[[str], None]) -> None:
        self._retener = retener
        self._al_escribir = al_escribir
        self._retenido = ""

    def fragmento(self, texto: str) -> None:
        if not self._retener:
            self._al_escribir(texto)
            return
        self._retenido += texto
        if _CIERRE_RAZONAMIENTO in self._retenido:
            self._retener = False
            resto = quitar_razonamiento(self._retenido)
            self._retenido = ""
            if resto:
                self._al_escribir(resto)

    def terminar(self) -> None:
        if self._retener and self._retenido:
            resto = quitar_razonamiento(self._retenido)
            if resto:
                self._al_escribir(resto)
        self._retenido = ""


def leer_llamadas(crudas: Any) -> list[LlamadaHerramienta]:
    """Las llamadas de un fragmento. Tolera argumentos que llegan como texto JSON.

    Ollama los entrega como objeto, pero algunos modelos los escriben como
    cadena. Lo que no se puede interpretar se entrega vacío, y la validación de
    la herramienta le devuelve el error al modelo.
    """
    if not isinstance(crudas, list):
        return []
    llamadas = []
    for cruda in crudas:
        funcion = cruda.get("function", {}) if isinstance(cruda, dict) else {}
        nombre = funcion.get("name")
        if not isinstance(nombre, str) or not nombre:
            continue
        argumentos = funcion.get("arguments", {})
        if isinstance(argumentos, str):
            try:
                argumentos = json.loads(argumentos) if argumentos.strip() else {}
            except json.JSONDecodeError:
                argumentos = {}
        if not isinstance(argumentos, dict):
            argumentos = {}
        llamadas.append(LlamadaHerramienta(nombre=nombre, argumentos=argumentos))
    return llamadas


class MotorOllama:
    def __init__(
        self,
        direccion: str,
        modelo: str,
        temperatura: float = 0.3,
        contexto: int = 8192,
        razonar: bool = False,
    ) -> None:
        self._url = direccion.rstrip("/") + "/api/chat"
        self._modelo = modelo
        self._temperatura = temperatura
        self._contexto = contexto
        # Los modelos que razonan antes de contestar tardan el doble; salvo que
        # se pida lo contrario, se les pide que no lo hagan. Los que no saben
        # razonar rechazan el pedido, y entonces se deja de mandar. Con
        # `razonar`, el modelo hace lo suyo y Ollama entrega el razonamiento en
        # un campo aparte, que no se muestra.
        self._pedir_sin_razonar = not razonar
        self._razona: bool | None = None

    def responder(
        self,
        mensajes: Sequence[Mensaje],
        herramientas: Sequence[dict[str, Any]],
        al_escribir: Callable[[str], None],
    ) -> Respuesta:
        cuerpo: dict[str, Any] = {
            "model": self._modelo,
            "messages": a_formato_ollama(mensajes),
            "tools": list(herramientas),
            "stream": True,
            "keep_alive": _MANTENER_CARGADO,
            "options": {"temperature": self._temperatura, "num_ctx": self._contexto},
        }
        if self._pedir_sin_razonar:
            cuerpo["think"] = False
        try:
            return self._pedir(cuerpo, al_escribir)
        except _NoSabeRazonar:
            log.info("%s no admite el parámetro «think»; se deja de mandar", self._modelo)
            self._pedir_sin_razonar = False
            cuerpo.pop("think")
            return self._pedir(cuerpo, al_escribir)

    def precargar(
        self, mensajes: Sequence[Mensaje], herramientas: Sequence[dict[str, Any]]
    ) -> None:
        """Carga el modelo y lee el prompt, para que la primera pregunta no lo pague.

        Leer el prompt con las herramientas cuesta unos cinco segundos en CPU;
        Ollama guarda lo leído y lo reusa mientras el comienzo no cambie. Se
        pide un solo token: lo que importa es la lectura, no la respuesta.
        """
        cuerpo: dict[str, Any] = {
            "model": self._modelo,
            "messages": a_formato_ollama(mensajes),
            "tools": list(herramientas),
            "stream": False,
            "keep_alive": _MANTENER_CARGADO,
            "options": {
                "temperature": self._temperatura,
                "num_ctx": self._contexto,
                "num_predict": 1,
            },
        }
        if self._pedir_sin_razonar:
            cuerpo["think"] = False
        try:
            self._pedir(cuerpo, lambda _fragmento: None)
        except _NoSabeRazonar:
            self._pedir_sin_razonar = False

    def razona(self) -> bool:
        """Si hay que retener el texto por si trae razonamiento mezclado.

        Arranca por la capacidad «thinking» que declara el modelo, y después se
        corrige con lo que se ve: muchos modelos que saben razonar respetan
        `think: false`, y retenerles el texto sólo costaría el streaming.
        """
        if self._razona is None:
            self._razona = "thinking" in self._capacidades()
            if self._razona:
                log.info("%s razona: se retiene el texto hasta </think>", self._modelo)
        return self._razona

    def _capacidades(self) -> list[str]:
        pedido = urllib.request.Request(
            self._url.removesuffix("/chat") + "/show",
            data=json.dumps({"model": self._modelo}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(pedido, timeout=30) as respuesta:
                capacidades = json.load(respuesta).get("capabilities", [])
        except (OSError, ValueError):
            # Si no se puede saber, se retiene por las dudas: peor es mostrar
            # el razonamiento que perder el streaming.
            return ["thinking"]
        return [str(c) for c in capacidades] if isinstance(capacidades, list) else []

    def _pedir(self, cuerpo: dict[str, Any], al_escribir: Callable[[str], None]) -> Respuesta:
        pedido = urllib.request.Request(
            self._url,
            data=json.dumps(cuerpo).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        texto: list[str] = []
        llamadas: list[LlamadaHerramienta] = []
        filtro = FiltroDeRazonamiento(self.razona(), al_escribir)
        try:
            with urllib.request.urlopen(pedido, timeout=_ESPERA_SEGUNDOS) as respuesta:
                for linea in respuesta:
                    if not linea.strip():
                        continue
                    fragmento = json.loads(linea)
                    if "error" in fragmento:
                        raise MotorNoDisponible(
                            f"Ollama respondió con un error: {fragmento['error']}"
                        )
                    mensaje = fragmento.get("message", {})
                    contenido = mensaje.get("content") or ""
                    if contenido:
                        texto.append(contenido)
                        filtro.fragmento(contenido)
                    llamadas.extend(leer_llamadas(mensaje.get("tool_calls")))
                    if fragmento.get("done"):
                        break
        except urllib.error.HTTPError as error:
            detalle = _detalle_de_error(error)
            if error.code == 400 and "think" in detalle:
                raise _NoSabeRazonar from error
            if error.code == 404:
                raise MotorNoDisponible(
                    f"Ollama no tiene el modelo «{self._modelo}». Bajalo con:\n"
                    f"    ollama pull {self._modelo}"
                ) from error
            raise MotorNoDisponible(f"Ollama respondió {error.code}: {detalle}") from error
        except urllib.error.URLError as error:
            raise MotorNoDisponible(
                f"No se pudo hablar con Ollama en {self._url} ({error.reason}).\n"
                "¿Está instalado y corriendo? Probá con `ollama list`; si no existe, "
                "mirá cómo instalarlo en CLAUDE.md."
            ) from error
        except json.JSONDecodeError as error:
            raise MotorNoDisponible(f"Ollama mandó algo que no es JSON: {error}") from error

        filtro.terminar()
        if self._razona is not None:
            crudo = "".join(texto)
            if _CIERRE_RAZONAMIENTO in crudo:
                self._razona = True
            elif crudo.strip():
                self._razona = False
        return Respuesta(texto=quitar_razonamiento("".join(texto)), llamadas=tuple(llamadas))


class _NoSabeRazonar(Exception):
    pass


def _detalle_de_error(error: urllib.error.HTTPError) -> str:
    try:
        crudo = error.read().decode("utf-8", "replace")
        return str(json.loads(crudo).get("error", crudo))
    except (OSError, ValueError, AttributeError):
        return str(error.reason)
