"""La computadora: volumen, brillo, apariencia, redes, estado, energía,
portapapeles, capturas y aplicaciones abiertas (funciones nuevas, 23/09/2026).

Todo con lo que trae Ubuntu, sin instalar nada: `wpctl` (PipeWire), logind por
D-Bus para el brillo (sin root), `gsettings`, `nmcli`, `bluetoothctl`,
`wl-clipboard`, el portal de capturas y `/proc` y `/sys` para el estado.

Cada función devuelve datos o lanza `ErrorDelEquipo` con un mensaje claro; qué
decirle al modelo lo arma la herramienta (`core/herramientas/equipo.py`).
"""

from __future__ import annotations

import configparser
import logging
import os
import re
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from ce_ce.sysint import energia

log = logging.getLogger(__name__)


class ErrorDelEquipo(Exception):
    pass


def _correr(comando: list[str], espera: float = 10) -> str:
    if shutil.which(comando[0]) is None:
        raise ErrorDelEquipo(f"No está instalado «{comando[0]}».")
    try:
        resultado = subprocess.run(
            comando, capture_output=True, text=True, timeout=espera, stdin=subprocess.DEVNULL
        )
    except subprocess.TimeoutExpired as error:
        raise ErrorDelEquipo(f"«{comando[0]}» tardó demasiado.") from error
    if resultado.returncode != 0:
        detalle = (resultado.stderr or resultado.stdout).strip().splitlines()
        raise ErrorDelEquipo(detalle[-1] if detalle else f"«{comando[0]}» falló.")
    return resultado.stdout.strip()


# --- Volumen ----------------------------------------------------------------------------


def volumen() -> tuple[int, bool]:
    """(porcentaje, silenciado) de la salida predeterminada."""
    texto = _correr(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
    encontrado = re.search(r"([\d.]+)", texto)
    if encontrado is None:
        raise ErrorDelEquipo("No entendí el volumen actual.")
    return round(float(encontrado[1]) * 100), "MUTED" in texto


def fijar_volumen(porcentaje: int) -> int:
    porcentaje = max(0, min(100, porcentaje))
    _correr(["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", f"{porcentaje}%"])
    _correr(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"])
    return porcentaje


def silenciar(silencio: bool) -> None:
    _correr(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if silencio else "0"])


# --- Brillo -----------------------------------------------------------------------------


def _pantalla() -> Path:
    for carpeta in sorted(Path("/sys/class/backlight").glob("*")):
        if (carpeta / "max_brightness").is_file():
            return carpeta
    raise ErrorDelEquipo("Esta computadora no deja cambiar el brillo de la pantalla.")


def brillo() -> int:
    pantalla = _pantalla()
    actual = int((pantalla / "brightness").read_text())
    maximo = int((pantalla / "max_brightness").read_text()) or 1
    return round(actual * 100 / maximo)


def fijar_brillo(porcentaje: int) -> int:
    """Por logind: lo deja hacer a la sesión activa sin permisos de root."""
    porcentaje = max(5, min(100, porcentaje))  # 0 dejaría la pantalla negra
    pantalla = _pantalla()
    maximo = int((pantalla / "max_brightness").read_text())
    _correr(
        [
            "gdbus", "call", "--system", "--dest", "org.freedesktop.login1",
            "--object-path", "/org/freedesktop/login1/session/auto",
            "--method", "org.freedesktop.login1.Session.SetBrightness",
            "backlight", pantalla.name, str(round(maximo * porcentaje / 100)),
        ]
    )  # fmt: skip
    return porcentaje


# --- Apariencia y avisos ------------------------------------------------------------------


def modo_oscuro() -> bool:
    return "dark" in _correr(["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"])


def fijar_modo_oscuro(oscuro: bool) -> None:
    valor = "prefer-dark" if oscuro else "default"
    _correr(["gsettings", "set", "org.gnome.desktop.interface", "color-scheme", valor])


def no_molestar() -> bool:
    texto = _correr(["gsettings", "get", "org.gnome.desktop.notifications", "show-banners"])
    return texto == "false"


def fijar_no_molestar(activo: bool) -> None:
    valor = "false" if activo else "true"
    _correr(["gsettings", "set", "org.gnome.desktop.notifications", "show-banners", valor])


# --- Redes ------------------------------------------------------------------------------


def wifi() -> bool:
    return _correr(["nmcli", "radio", "wifi"]) == "enabled"


def fijar_wifi(prendido: bool) -> None:
    _correr(["nmcli", "radio", "wifi", "on" if prendido else "off"])


def red() -> str:
    """Las conexiones activas y la dirección local, como para decirlas."""
    conexiones = []
    for linea in _correr(["nmcli", "-t", "-f", "TYPE,STATE,CONNECTION", "device"]).splitlines():
        tipo, estado, nombre = (linea.split(":") + ["", "", ""])[:3]
        if estado == "connected" and tipo in ("wifi", "ethernet"):
            conexiones.append(f"{'Wi-Fi' if tipo == 'wifi' else 'cable'} «{nombre}»")
    direcciones = re.findall(r"inet (\d+\.\d+\.\d+\.\d+)", _correr(["ip", "-4", "addr"]))
    locales = [d for d in direcciones if not d.startswith("127.")]
    if not conexiones:
        return "Sin conexión a ninguna red."
    return f"Conectada por {', '.join(conexiones)}; dirección local {', '.join(locales)}."


def bluetooth() -> bool:
    return "Powered: yes" in _correr(["bluetoothctl", "show"])


def fijar_bluetooth(prendido: bool) -> None:
    _correr(["bluetoothctl", "power", "on" if prendido else "off"])


# --- Estado -----------------------------------------------------------------------------


def _uso_de_cpu() -> int:
    def leer() -> tuple[int, int]:
        valores = [int(v) for v in Path("/proc/stat").read_text().split("\n")[0].split()[1:]]
        return sum(valores), valores[3] + valores[4]  # total, ocioso + espera

    total1, ocioso1 = leer()
    time.sleep(0.3)
    total2, ocioso2 = leer()
    return round(100 * (1 - (ocioso2 - ocioso1) / max(1, total2 - total1)))


def _memoria() -> tuple[float, float]:
    datos = {}
    for linea in Path("/proc/meminfo").read_text().splitlines():
        clave, valor = linea.split(":", 1)
        datos[clave] = int(valor.split()[0])
    total = datos["MemTotal"] / 1024**2
    return total - datos["MemAvailable"] / 1024**2, total


def _temperatura() -> float | None:
    medidas = []
    for zona in Path("/sys/class/thermal").glob("thermal_zone*"):
        try:
            medidas.append(int((zona / "temp").read_text()) / 1000)
        except (OSError, ValueError):
            continue
    validas = [m for m in medidas if 0 < m < 120]
    return max(validas) if validas else None


def estado() -> str:
    partes = []
    nivel = energia.nivel_de_bateria()
    if nivel is not None:
        partes.append(
            f"Batería al {nivel} %, " + ("a batería" if energia.a_bateria() else "enchufada")
        )
    partes.append(f"CPU al {_uso_de_cpu()} %")
    usada, total = _memoria()
    partes.append(f"memoria {usada:.1f} de {total:.1f} GB")
    disco = shutil.disk_usage(Path.home())
    partes.append(f"disco con {disco.free / 1024**3:.0f} GB libres de {disco.total / 1024**3:.0f}")
    temperatura = _temperatura()
    if temperatura is not None:
        partes.append(f"temperatura {temperatura:.0f} °C")
    segundos = float(Path("/proc/uptime").read_text().split()[0])
    horas, minutos = divmod(int(segundos // 60), 60)
    partes.append(f"prendida hace {horas} h {minutos} min")
    return "; ".join(partes) + "."


# --- Energía y sesión ---------------------------------------------------------------------


def bloquear() -> None:
    _correr(["loginctl", "lock-session"])


def energia_del_equipo(accion: str) -> None:
    comandos = {
        "suspender": ["systemctl", "suspend"],
        "apagar": ["systemctl", "poweroff"],
        "reiniciar": ["systemctl", "reboot"],
        "cerrar_sesion": ["gnome-session-quit", "--logout", "--no-prompt"],
    }
    if accion not in comandos:
        raise ErrorDelEquipo(f"No sé «{accion}».")
    # Desacoplado: apagar o cerrar la sesión termina con Cece también.
    subprocess.Popen(
        comandos[accion],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


# --- Portapapeles -------------------------------------------------------------------------


def leer_portapapeles() -> tuple[str, str]:
    """(texto, tipo). Si lo copiado no es texto (una imagen), texto vacío y su tipo."""
    tipos = _correr(["wl-paste", "--list-types"], espera=5).splitlines()
    if not tipos:
        return "", ""
    de_texto = [t for t in tipos if t.startswith("text/plain")] or [
        t for t in tipos if t.startswith("text/") or t in ("UTF8_STRING", "STRING", "TEXT")
    ]
    if not de_texto:
        return "", tipos[0]
    return _correr(["wl-paste", "--no-newline", "--type", de_texto[0]], espera=5), de_texto[0]


def escribir_portapapeles(texto: str) -> None:
    if shutil.which("wl-copy") is None:
        raise ErrorDelEquipo("No está instalado «wl-copy».")
    # wl-copy queda vivo sirviendo el texto: no se espera a que termine.
    proceso = subprocess.Popen(
        ["wl-copy"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )  # fmt: skip
    assert proceso.stdin is not None
    proceso.stdin.write(texto.encode())
    proceso.stdin.close()


# --- Captura de pantalla --------------------------------------------------------------------


def captura_de_pantalla(destino: Path) -> Path:
    """Por el portal de escritorio (en Wayland, lo único que deja capturar).

    La primera vez GNOME puede preguntar si se le permite a Ce.Ce: es un
    diálogo del sistema, a propósito.
    """
    import gi

    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib

    contexto = GLib.MainContext.new()
    contexto.push_thread_default()
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        testigo = f"cece{os.getpid()}{int(time.monotonic() * 1000)}"
        remitente = bus.get_unique_name().lstrip(":").replace(".", "_")
        ruta = f"/org/freedesktop/portal/desktop/request/{remitente}/{testigo}"
        resultado: dict[str, object] = {}

        def respuesta(_c, _s, _r, _i, _n, parametros) -> None:  # type: ignore[no-untyped-def]
            codigo, datos = parametros.unpack()
            resultado["codigo"] = codigo
            resultado["uri"] = datos.get("uri", "")

        suscripcion = bus.signal_subscribe(
            "org.freedesktop.portal.Desktop", "org.freedesktop.portal.Request", "Response",
            ruta, None, Gio.DBusSignalFlags.NO_MATCH_RULE, respuesta,
        )  # fmt: skip
        bus.call_sync(
            "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
            "org.freedesktop.portal.Screenshot", "Screenshot",
            GLib.Variant("(sa{sv})", ("", {
                "handle_token": GLib.Variant("s", testigo),
                "interactive": GLib.Variant("b", False),
            })),
            None, Gio.DBusCallFlags.NONE, 5000, None,
        )  # fmt: skip
        limite = time.monotonic() + 60
        while "codigo" not in resultado and time.monotonic() < limite:
            contexto.iteration(True)
        bus.signal_unsubscribe(suscripcion)
    finally:
        contexto.pop_thread_default()
    if resultado.get("codigo") != 0 or not resultado.get("uri"):
        raise ErrorDelEquipo("No se pudo sacar la captura (¿se negó el permiso?).")
    origen = Path(Gio.File.new_for_uri(str(resultado["uri"])).get_path() or "")
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(origen, destino)
    return destino


# --- Aplicaciones abiertas -----------------------------------------------------------------


@dataclass(frozen=True)
class AplicacionAbierta:
    nombre: str
    pids: tuple[int, ...]


def _ejecutables_del_menu() -> dict[str, str]:
    """Programa → nombre visible, desde los `.desktop` del menú."""
    from ce_ce.sysint.escritorio import _carpetas_de_aplicaciones, listar_aplicaciones

    nombres = {a.id: a.nombre for a in listar_aplicaciones()}
    programas: dict[str, str] = {}
    for carpeta in _carpetas_de_aplicaciones():
        for archivo in carpeta.glob("*.desktop") if carpeta.is_dir() else []:
            if archivo.stem not in nombres:
                continue
            lector = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                lector.read(archivo, encoding="utf-8")
                exec_ = lector["Desktop Entry"].get("Exec", "")
            except (configparser.Error, KeyError, UnicodeDecodeError, OSError):
                continue
            partes = [p for p in exec_.split() if "=" not in p and p != "env"]
            if partes:
                programa = Path(partes[0]).name
                # Un programa de sistema compartido (flatpak, sh) no dice nada.
                if programa not in ("flatpak", "sh", "bash", "python3", "gjs"):
                    programas.setdefault(programa, nombres[archivo.stem])
    return programas


def aplicaciones_abiertas() -> list[AplicacionAbierta]:
    programas = _ejecutables_del_menu()
    propio = os.getpid()
    encontradas: dict[str, list[int]] = {}
    for carpeta in Path("/proc").iterdir():
        if not carpeta.name.isdecimal() or int(carpeta.name) == propio:
            continue
        try:
            if carpeta.stat().st_uid != os.getuid():
                continue
            comm = (carpeta / "comm").read_text().strip()
            argv0 = (carpeta / "cmdline").read_bytes().split(b"\0")[0].decode("utf-8", "replace")
        except OSError:
            continue
        for candidato in (Path(argv0).name, comm):
            if candidato in programas:
                encontradas.setdefault(programas[candidato], []).append(int(carpeta.name))
                break
    return [AplicacionAbierta(n, tuple(p)) for n, p in sorted(encontradas.items())]


def cerrar(pids: tuple[int, ...]) -> None:
    """Pide cerrar (SIGTERM): la aplicación puede guardar o preguntar."""
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        except PermissionError as error:
            raise ErrorDelEquipo(f"No tengo permiso para cerrar el proceso {pid}.") from error


# --- Abrir ----------------------------------------------------------------------------------


def abrir(direccion: str) -> None:
    """Un archivo con su programa, una página en el navegador, un mailto:…"""
    if shutil.which("gio") is None:
        raise ErrorDelEquipo("No está instalado «gio».")
    subprocess.Popen(
        ["gio", "open", direccion],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )  # fmt: skip
