"""Punto de entrada del comando `ce-ce`.

Sin opciones abre la ventana. `--consola` abre la charla en la terminal, que
sirve para probar el cerebro sin interfaz y es lo único que anda sin sesión
gráfica (por SSH, por ejemplo).
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from dataclasses import replace
from pathlib import Path

from ce_ce import APP_TITULO, NOMBRE_ASISTENTE, VERSION
from ce_ce.core import config as configuracion
from ce_ce.core import paths
from ce_ce.core.cerebro.agente import Agente
from ce_ce.core.cerebro.claude import AgenteConClaude
from ce_ce.core.cerebro.factory import crear_motor
from ce_ce.core.cerebro.motor import MotorNoDisponible
from ce_ce.core.herramientas.sistema import registro_de_fabrica
from ce_ce.core.logging_setup import setup_logging
from ce_ce.core.memoria import Memoria, para_el_prompt
from ce_ce.core.seguridad import pin
from ce_ce.core.seguridad.guardian import Autorizacion, Guardian, PedidoConfirmacion
from ce_ce.sysint.comando import este_comando
from ce_ce.sysint.secreto import leer_secreto

_SALIR = {"salir", "chau", "/salir", "/q"}


_AVISO_BLOQ_NUM = (
    "    (Llegaron teclas que no son números. Si usás el teclado numérico, "
    "fijate que Bloq Num esté prendido.)"
)


def pedir_secreto(indicacion: str) -> str | None:
    """Lee dígitos mostrando «•». None si se canceló o se dejó vacío."""
    lectura = leer_secreto(indicacion)
    if lectura.hubo_otras_teclas:
        print(_AVISO_BLOQ_NUM)
    if lectura.cancelada or not lectura.digitos:
        return None
    return lectura.digitos


class ConfirmadorDeConsola:
    """Pide la contraseña tecleada; se ve un «•» por dígito, nunca el número."""

    def pedir_pin(self, pedido: PedidoConfirmacion) -> str | None:
        if pedido.elegir:
            return self._elegir(pedido)
        if pedido.hubo_error:
            print("  ✗ Contraseña incorrecta.")
        print(f"\n  ⚠ {NOMBRE_ASISTENTE} quiere: {pedido.accion}")
        for numero, accion in enumerate(pedido.acciones, 1):
            print(f"      {numero}. {accion}")
        print(f"    Escribí la contraseña para autorizarlo ({pedido.intentos_restantes} intentos),")
        print("    o dejalo vacío para cancelar.")
        return pedir_secreto("    Contraseña: ")

    def _elegir(self, pedido: PedidoConfirmacion) -> str | None:
        """De a cuántas autorizar: se teclea el número de la opción (no es la
        contraseña; ésa se pide después)."""
        cantidad = len(pedido.acciones)
        print(f"\n  ⚠ Las siguientes {cantidad} tareas necesitan autorización escrita:")
        for numero, accion in enumerate(pedido.acciones, 1):
            print(f"      {numero}. {accion}")
        for numero, tamanio in enumerate(pedido.elegir, 1):
            texto = (
                "una por una" if tamanio == 1
                else "todas juntas" if tamanio >= cantidad
                else f"de a {tamanio}"
            )  # fmt: skip
            print(f"    {numero}) Autorizar {texto}")
        try:
            eleccion = input("    Opción (vacío para cancelar): ").strip()
        except EOFError:
            return None
        if eleccion.isascii() and eleccion.isdigit() and 1 <= int(eleccion) <= len(pedido.elegir):
            return str(pedido.elegir[int(eleccion) - 1])
        return None


class OyenteDeConsola:
    def __init__(self) -> None:
        self._escribiendo = False

    def al_escribir(self, fragmento: str) -> None:
        if not self._escribiendo:
            print(f"{NOMBRE_ASISTENTE}: ", end="")
            self._escribiendo = True
        print(fragmento, end="", flush=True)

    def al_avisar(self, texto: str) -> None:
        self.cortar()
        print(f"  ({texto})")

    def al_usar_herramienta(
        self,
        nombre: str,
        accion: str,
        autorizacion: Autorizacion,
        resultado: str,
        error: str = "",
    ) -> None:
        self.cortar()
        if error:
            print(f"  ✗ {accion} [falló: {error}]")
            return
        marca = "·" if autorizacion.permite else "✗"
        print(f"  {marca} {accion} [{autorizacion.value}]")

    def al_descartar_respuesta(self) -> None:
        # Lo impreso no se puede borrar: se avisa que lo que sigue lo reemplaza.
        self.cortar()
        print("  (corrijo)")

    def cortar(self) -> None:
        if self._escribiendo:
            print()
            self._escribiendo = False


def consola(cfg: configuracion.Config) -> int:
    guardian = Guardian(
        ConfirmadorDeConsola(),
        verificar=lambda escrito: pin.verificar(escrito, cfg.seguridad.pin_hash),
        intentos=cfg.seguridad.intentos,
    )
    # La consola también recuerda; los recordatorios se agendan, pero los avisa
    # la ventana (la consola no tiene reloj propio).
    memoria = Memoria()
    from ce_ce.core.cerebro.enrutador import Enrutador
    from ce_ce.core.herramientas.todas import por_tema
    from ce_ce.sysint import equipo
    from ce_ce.sysint.gmail import GmailDeGoogle
    from ce_ce.sysint.google_agenda import CalendarioDeGoogle, TareasDeGoogle
    from ce_ce.sysint.google_drive import GoogleDrive
    from ce_ce.sysint.onedrive import OneDrive
    from ce_ce.sysint.osm import OpenStreetMap

    local = Agente(
        crear_motor(cfg.cerebro),
        registro_de_fabrica(memoria),
        guardian,
        recuerdos=lambda: para_el_prompt(memoria.recuerdos()),
        enrutador=Enrutador(
            por_tema(
                memoria,
                None,
                abrir=equipo.abrir,
                internet=cfg.internet.permitir,
                terminal=cfg.terminal.permitir,
                lectura_sin_contrasena=lambda: cfg.terminal.lectura_sin_contrasena,
                modificacion_sin_contrasena=lambda: cfg.terminal.modificacion_sin_contrasena,
                nubes=lambda: [OneDrive(), GoogleDrive()],
                calendario=CalendarioDeGoogle(),
                tareas=TareasDeGoogle(),
                correo=GmailDeGoogle(),
                mapas=OpenStreetMap(),
            )
        ),
    )
    # Con Claude apagado, el local hace todo (core/cerebro/claude.py).
    agente = AgenteConClaude(
        local,
        usar=cfg.claude.usar,
        modelo=cfg.claude.modelo,
        recuerdos=lambda: para_el_prompt(memoria.recuerdos()),
    )
    cerebro = f"Claude {cfg.claude.modelo}" if cfg.claude.usar else f"modelo {cfg.cerebro.modelo}"
    print(f"{APP_TITULO} {VERSION} — {cerebro}. «salir» para terminar.\n")
    try:
        return _charlar(agente)
    finally:
        agente.cerrar()


def _charlar(agente: AgenteConClaude) -> int:
    while True:
        try:
            texto = input("Vos: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not texto:
            continue
        if texto.casefold() in _SALIR:
            return 0

        oyente = OyenteDeConsola()
        try:
            agente.enviar(texto, oyente)
        except MotorNoDisponible as error:
            oyente.cortar()
            print(f"\n{error}\n", file=sys.stderr)
            continue
        except KeyboardInterrupt:
            oyente.cortar()
            print("(cortado)")
            continue
        oyente.cortar()
        print()


def cambiar_pin(cfg: configuracion.Config) -> int:
    if pin.es_hash_valido(cfg.seguridad.pin_hash):
        actual = pedir_secreto("Contraseña actual: ")
        if actual is None or not pin.verificar(actual, cfg.seguridad.pin_hash):
            print("Contraseña incorrecta.", file=sys.stderr)
            return 1
    nueva = pedir_secreto(f"Contraseña nueva ({pin.LARGO_MINIMO} a {pin.LARGO_MAXIMO} dígitos): ")
    if nueva is None or not pin.es_pin_valido(nueva):
        print("Tiene que ser numérica, de 4 a 12 dígitos.", file=sys.stderr)
        return 1
    if pedir_secreto("Repetila: ") != nueva:
        print("No coinciden.", file=sys.stderr)
        return 1
    nueva_cfg = replace(cfg, seguridad=replace(cfg.seguridad, pin_hash=pin.hashear(nueva)))
    configuracion.guardar(nueva_cfg)
    print(f"Listo. Guardada en {paths.config_file()}.")
    return 0


def atajo(instalar: bool) -> int:
    """Agrega o quita el atajo Super+C de GNOME (ver `sysint/atajo_gnome.py`)."""
    from ce_ce.sysint import atajo_gnome

    try:
        if not instalar:
            atajo_gnome.quitar()
            print("Listo: se quitó Super+C.")
            return 0
        otro = atajo_gnome.ocupada_por()
        if otro:
            print(f"Super+C ya lo usa «{otro}». Cambialo en Configuración → Teclado.")
            return 1
        atajo_gnome.instalar(f"{este_comando()} --dictar")
    except atajo_gnome.SinAtajosDeGnome as error:
        print(error, file=sys.stderr)
        return 1
    print("Listo: Super+C le habla a Cece desde cualquier ventana.")
    print("Se quita con: ce-ce --quitar-atajo")
    return 0


def instalar(actualizar: bool) -> int:
    """`--instalar` desde el repositorio, o `--actualizar` desde donde sea (Fase 7)."""
    from ce_ce.sysint import atajo_gnome, autoarranque, instalacion

    if actualizar:
        datos = instalacion.instalada()
        if datos is None:
            print(
                "Ce.Ce no está instalada. Instalala con: uv run ce-ce --instalar", file=sys.stderr
            )
            return 1
        repositorio: Path | None = datos.repositorio
    else:
        repositorio = instalacion.repositorio_de_este_codigo()
    if repositorio is None or not repositorio.is_dir():
        print(
            f"No encuentro el repositorio de Ce.Ce ({repositorio}). "
            "Corré `uv run ce-ce --instalar` desde su carpeta.",
            file=sys.stderr,
        )
        return 1
    try:
        instalacion.instalar(repositorio, avisar=lambda texto: print(texto, flush=True))
    except instalacion.NoSePudoInstalar as error:
        print(f"No se pudo instalar: {error}", file=sys.stderr)
        return 1
    comando = este_comando()
    # Lo que ya apuntaba al repositorio pasa a apuntar a lo instalado.
    if atajo_gnome.instalado():
        atajo_gnome.instalar(f"{comando} --dictar")
        print("Super+C ahora abre la Cece instalada.")
    if autoarranque.instalado():
        autoarranque.instalar(comando)
        print("El inicio de sesión ahora abre la Cece instalada.")
    print("Aparece en el menú de aplicaciones como «Cece». Si estaba abierta, reiniciala")
    print("(Ctrl+Q y volvé a abrirla) para usar esta versión.")
    return 0


def desinstalar() -> int:
    from ce_ce.sysint import atajo_gnome, autoarranque, instalacion

    if instalacion.instalada() is None and not instalacion.carpeta().exists():
        print("Ce.Ce no está instalada.")
        return 0
    print(f"Se va a borrar el programa instalado ({instalacion.carpeta()}), su entrada del")
    print("menú, Super+C y el arranque con la sesión.")
    if not _si("¿Seguir?"):
        print("No se borró nada.")
        return 0
    datos = _si(
        "¿Borrar también tus charlas guardadas, lo que Cece recuerda, la configuración y "
        "los modelos de dictado?"
    )
    voces = _si(
        "¿Y las voces? La tuya (es_AR-cece) no se puede volver a bajar de ningún lado."
    ) and _si("¿Seguro? Escribí «s» otra vez para borrar la voz es_AR-cece.")
    if atajo_gnome.instalado():
        atajo_gnome.quitar()
    autoarranque.quitar()
    for ruta in instalacion.desinstalar(borrar_datos=datos, borrar_voces=voces):
        print(f"  borrado: {ruta}")
    print("Listo. El repositorio no se tocó: se vuelve a instalar con `uv run ce-ce --instalar`.")
    return 0


def _si(pregunta: str) -> bool:
    try:
        return input(f"{pregunta} [s/N] ").strip().casefold() in {"s", "si", "sí"}
    except EOFError:
        return False


def main(argv: list[str] | None = None) -> int:
    analizador = argparse.ArgumentParser(prog="ce-ce", description=APP_TITULO)
    analizador.add_argument("--consola", action="store_true", help="charlar en la terminal")
    analizador.add_argument("--cambiar-pin", action="store_true", help="cambiar la contraseña")
    analizador.add_argument("--depurar", action="store_true", help="registro detallado")
    analizador.add_argument(
        "--dictar", action="store_true", help="empezar o dejar de escuchar (lo usa Super+C)"
    )
    analizador.add_argument(
        "--instalar-atajo", action="store_true", help="Super+C para hablarle a Cece (GNOME)"
    )
    analizador.add_argument("--quitar-atajo", action="store_true", help="quitar Super+C")
    analizador.add_argument(
        "--instalar", action="store_true", help="instalar Ce.Ce (independiente del repositorio)"
    )
    analizador.add_argument(
        "--actualizar", action="store_true", help="instalar la versión del repositorio"
    )
    analizador.add_argument("--desinstalar", action="store_true", help="sacar la instalación")
    analizador.add_argument(
        "--segundo-plano",
        action="store_true",
        help="arrancar sin mostrar la ventana (lo usa el inicio de sesión)",
    )
    argumentos = analizador.parse_args(argv)

    paths.ensure_dirs()
    setup_logging("DEBUG" if argumentos.depurar else "WARNING")
    try:
        cfg = configuracion.cargar()
    except configuracion.ConfigError as error:
        print(error, file=sys.stderr)
        return 2

    if argumentos.cambiar_pin:
        return cambiar_pin(cfg)
    if argumentos.instalar or argumentos.actualizar:
        return instalar(actualizar=argumentos.actualizar)
    if argumentos.desinstalar:
        return desinstalar()
    if argumentos.instalar_atajo or argumentos.quitar_atajo:
        return atajo(instalar=argumentos.instalar_atajo)
    if argumentos.dictar:
        from ce_ce.app import correr, dictar_en_la_abierta

        return 0 if dictar_en_la_abierta() else correr([sys.argv[0]], dictar=True)
    logging.getLogger(__name__).info("Configuración: %s", paths.config_file())
    if argumentos.consola:
        return consola(cfg)
    if not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        print("No hay sesión gráfica: se abre la charla en la terminal.\n", file=sys.stderr)
        return consola(cfg)

    from ce_ce.app import correr

    return correr([sys.argv[0]], segundo_plano=argumentos.segundo_plano)


if __name__ == "__main__":
    sys.exit(main())
