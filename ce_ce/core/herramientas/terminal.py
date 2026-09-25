"""Ejecutar comandos: lo que cubre todo lo que no tiene herramienta propia.

Decidido por el usuario (23/09/2026): los comandos de **sólo lectura** corren
sin contraseña; todo lo demás la pide, mostrando el comando exacto. Las dos
cosas se cambian en Preferencias.

«Sólo lectura» es una lista cerrada, y cada comando con sus reglas: `find` sin
`-delete` ni `-exec`, `git` sólo para mirar, `systemctl` sólo `status`… y nada
de `;`, `|`, `>`, `$( )`: con esos, un comando inofensivo encadena otro que no
lo es. Ante la duda, no es de lectura y se pide la clave: el error barato.

Nunca `sudo`: pediría la contraseña del sistema en una terminal que no existe.
"""

from __future__ import annotations

import os
import shlex
import signal
import subprocess
from collections.abc import Callable
from pathlib import Path

from ce_ce.core.herramientas.base import Herramienta, Parametro

ESPERA_S = 60
MAXIMO_DE_SALIDA = 6000
# Los comodines (* ?) sí: en un comando de lectura los expande el código.
_METACARACTERES = set(";|&<>`$(){}\n\\")

# Comando → qué argumentos no puede llevar (o qué subcomandos sí), para seguir
# siendo de sólo lectura. None: cualquier argumento.
_LIBRES = {
    "ls", "cat", "head", "tail", "wc", "df", "du", "free", "uptime", "uname", "whoami",
    "cal", "lsblk", "lscpu", "lsusb", "lspci", "ps", "pgrep", "which", "whereis", "file",
    "stat", "pwd", "hostname", "id", "groups", "nproc", "echo", "grep", "lsof", "locale",
    "sensors", "dpkg-query", "printenv", "basename", "dirname", "realpath", "md5sum",
    "sha256sum", "diff", "cmp", "nl", "column",
}  # fmt: skip
_SUBCOMANDOS = {
    "git": {"status", "log", "diff", "show", "blame", "shortlog", "describe", "ls-files"},
    "systemctl": {"status", "is-active", "is-enabled", "is-failed", "list-units", "list-timers"},
    "apt": {"list", "show", "search", "policy"},
    "snap": {"list", "info", "find"},
    "flatpak": {"list", "info", "search"},
    "ip": {"addr", "a", "address", "route", "r", "link", "neigh"},
    "nmcli": {"general", "device", "d", "connection", "c"},  # sólo mirando (ver abajo)
    "timedatectl": {"status"},
    "hostnamectl": {"status"},
    "journalctl": None,  # salvo lo que borra (ver abajo)
    "dpkg": None,  # sólo -l, -L, -s, -S (ver abajo)
    "find": None,  # salvo -delete, -exec… (ver abajo)
    "date": None,  # salvo -s (cambiar la hora)
    "sort": None,  # salvo -o (escribe un archivo)
    "tree": None,  # salvo -o
}
_PROHIBIDOS = {
    "find": {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0",
             "-fprintf", "-fls"},
    "journalctl": {"--vacuum-size", "--vacuum-time", "--vacuum-files", "--rotate", "--flush"},
    "date": {"-s", "--set"},
    "sort": {"-o", "--output"},
    "tree": {"-o"},
    "nmcli": {"up", "down", "modify", "delete", "add", "edit", "reload", "on", "off",
              "connect", "disconnect", "set", "reapply", "import", "export"},
    "ip": {"add", "del", "delete", "change", "replace", "set", "flush"},
}  # fmt: skip
_SUBIR_PERMISOS = {"sudo", "su", "pkexec", "doas", "run0"}
# Los que se quedan esperando que alguien escriba: cortarían por tiempo.
_INTERACTIVOS = {"vim", "vi", "nano", "less", "more", "top", "htop", "man", "ssh", "python3",
                 "python", "bash", "sh", "watch"}  # fmt: skip


def es_de_lectura(comando: str) -> bool:
    if not comando.strip() or any(c in _METACARACTERES for c in comando):
        return False
    try:
        partes = shlex.split(comando)
    except ValueError:
        return False
    programa, argumentos = Path(partes[0]).name, partes[1:]
    if programa in _LIBRES:
        return True
    if programa not in _SUBCOMANDOS:
        return False
    if any(a.split("=")[0] in _PROHIBIDOS.get(programa, set()) for a in argumentos):
        return False
    permitidos = _SUBCOMANDOS[programa]
    if programa == "dpkg":
        return bool(argumentos) and argumentos[0] in {"-l", "-L", "-s", "-S", "--list"}
    if permitidos is None:
        return True
    if programa == "git":
        # «git -C carpeta status»: la carpeta no es el subcomando.
        argumentos = [a for i, a in enumerate(argumentos) if not (i and argumentos[i - 1] == "-C")]
    primero = next((a for a in argumentos if not a.startswith("-")), None)
    # Sin subcomando todos muestran algo (estado o ayuda): nada que cambie.
    return primero is None or primero in permitidos


def comprobar(comando: str) -> str | None:
    try:
        partes = shlex.split(comando)
    except ValueError:
        return "El comando tiene comillas sin cerrar."
    if not partes:
        return "El comando está vacío."
    programa = Path(partes[0]).name
    if programa in _SUBIR_PERMISOS or any(p in _SUBIR_PERMISOS for p in partes):
        return (
            "No uso sudo ni pido permisos de administrador: pediría la contraseña del "
            "sistema en una terminal que no existe. Si hace falta, que lo corra el usuario."
        )
    if programa in _INTERACTIVOS and not (len(partes) > 1 and partes[1] == "--version"):
        return f"«{programa}» espera que alguien escriba: no lo puedo usar así."
    return None


def ejecutar(comando: str) -> str:
    problema = comprobar(comando)
    if problema:
        return problema
    if es_de_lectura(comando):
        # Sin shell: el comando es exactamente eso, sin expansiones.
        orden: list[str] | str = _expandir(shlex.split(comando))
        con_shell = False
    else:
        orden, con_shell = comando, True
    try:
        codigo, salida, cortado = _correr_con_tope(orden, con_shell)
    except FileNotFoundError:
        return f"No existe el comando «{shlex.split(comando)[0]}»."
    if codigo is None:
        return f"El comando pasó los {ESPERA_S} s y lo corté.\n{salida}".strip()
    recorte = salida + ("\n… (recortado)" if cortado else "")
    return f"Salió con código {codigo}.\n{recorte.strip() or '(sin salida)'}"


def _correr_con_tope(orden: list[str] | str, con_shell: bool) -> tuple[int | None, str, bool]:
    """(código, salida, si se recortó). Lee hasta el tope y ahí corta el proceso:
    `capture_output` juntaría todo en memoria (un `cat /dev/urandom` la llenaría)."""
    import selectors
    import time

    proceso = subprocess.Popen(
        orden, shell=con_shell, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL, cwd=Path.home(), executable="/bin/bash" if con_shell else None,
        start_new_session=True,
    )  # fmt: skip
    assert proceso.stdout is not None
    tope = MAXIMO_DE_SALIDA * 4  # en bytes: un carácter puede ocupar varios
    leido = bytearray()
    limite = time.monotonic() + ESPERA_S
    selector = selectors.DefaultSelector()
    selector.register(proceso.stdout, selectors.EVENT_READ)
    cortado = vencido = False
    while True:
        restante = limite - time.monotonic()
        if restante <= 0:
            vencido = True
            break
        if not selector.select(timeout=min(restante, 0.5)):
            if proceso.poll() is not None:
                break
            continue
        bloque = os.read(proceso.stdout.fileno(), 65536)
        if not bloque:
            break
        leido += bloque
        if len(leido) > tope:
            cortado = True
            break
    selector.close()
    if vencido or cortado:
        try:
            os.killpg(proceso.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    proceso.stdout.close()
    codigo = proceso.wait()
    texto = leido.decode("utf-8", errors="replace")
    cortado = cortado or len(texto) > MAXIMO_DE_SALIDA
    return (None if vencido else codigo), texto[:MAXIMO_DE_SALIDA], cortado


def _expandir(partes: list[str]) -> list[str]:
    """`~` y comodines, como los expandiría bash (desde la carpeta personal)."""
    import glob

    resultado = [partes[0]]
    for parte in partes[1:]:
        parte = str(Path(parte).expanduser()) if parte.startswith("~") else parte
        if "*" in parte or "?" in parte:
            encontrados = sorted(
                glob.glob(parte, root_dir=None if parte.startswith("/") else Path.home())
            )
            resultado.extend(encontrados or [parte])
        else:
            resultado.append(parte)
    return resultado


def sin_contrasena(
    comando: str, lectura: Callable[[], bool], modificacion: Callable[[], bool]
) -> bool:
    """Si este comando corre sin pedir la clave, según Preferencias.

    Dos tipos: los de lectura y los que modifican. Un tercero, con sudo, no
    llega hasta acá: `comprobar` lo rechaza antes.
    """
    return lectura() if es_de_lectura(comando) else modificacion()


def herramientas_de_terminal(
    lectura_sin_contrasena: Callable[[], bool],
    modificacion_sin_contrasena: Callable[[], bool] = lambda: False,
) -> list[Herramienta]:
    return [
        Herramienta(
            nombre="ejecutar_comando",
            descripcion=(
                "Ejecuta un comando de terminal de Linux y devuelve lo que muestra. Para lo "
                "que ninguna otra herramienta hace. Los que sólo miran (ls, df, uptime, "
                "git status…) corren directo; los demás requieren que el usuario lo "
                "confirme. Nunca uses sudo."
            ),
            parametros=(Parametro("comando", "string", "El comando exacto, como en bash."),),
            ejecutar=ejecutar,
            destructiva=True,
            inofensiva_si=lambda comando: sin_contrasena(
                comando, lectura_sin_contrasena, modificacion_sin_contrasena
            ),
            disparadores=(r"\b(ejecuta|corre|correme|ejecutame) (el comando|en la terminal)\b",),
            describir=lambda comando: f"Ejecutar en la terminal: {comando}",
            comprobar=comprobar,
        )
    ]
