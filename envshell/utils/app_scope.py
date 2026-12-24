"""Launch apps in independent user scopes, retaining the current Wayland environment."""
import logging
import os
from pathlib import Path
import shutil
import subprocess
import threading
import uuid
import signal

_LOG = logging.getLogger("envshell.app_scope")


def scope_command(args, background=False):
    argv = [os.fspath(arg) for arg in args]
    if not argv or not argv[0]:
        raise ValueError("No hay comando para abrir")
    executable = shutil.which(argv[0])
    runner = shutil.which("systemd-run")
    if not executable or not runner:
        raise OSError("No se encontró la aplicación o systemd-run")
    name = "app-envshell-" + uuid.uuid4().hex + ".scope"
    return [runner, "--user", "--scope", "--quiet", "--collect",
            "--slice=" + ("background.slice" if background else "app.slice"),
            "--unit=" + name, "--property=PartOf=graphical-session.target",
            "--", executable, *argv[1:]]


def spawn_scoped(args, *, background=False):
    """No unscoped fallback: errors must not accidentally launch inside Panel/Dock."""
    proc = subprocess.Popen(scope_command(args, background),
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)
    def reap():
        if proc.wait() != 0:
            _LOG.warning("No se pudo iniciar o finalizó con error una aplicación del scope")
    threading.Thread(target=reap, daemon=True).start()
    return proc


def launch_desktop(info):
    filename = info.get_filename() if hasattr(info, "get_filename") else None
    if filename and Path(filename).is_file():
        return spawn_scoped(["gio", "launch", filename])
    desktop_id = info.get_id() if hasattr(info, "get_id") else None
    if desktop_id and not desktop_id.startswith("-") and desktop_id.endswith(".desktop") and shutil.which("gtk-launch"):
        return spawn_scoped(["gtk-launch", desktop_id])
    raise ValueError("No se encontró una entrada de escritorio válida para abrir")


def stop_panel_bluetooth():
    """Only stop direct bluetoothctl children of *this* Panel, on orderly exit."""
    # pidfd binds the signal to the verified task; never signal a recycled PID.
    if not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        return
    parent = os.getpid()
    try:
        candidates = Path(f"/proc/{parent}/task/{parent}/children").read_text().split()
        # Children can be created by other threads too.
        for task in Path(f"/proc/{parent}/task").iterdir():
            try:
                candidates.extend((task / "children").read_text().split())
            except OSError:
                pass
    except OSError:
        return
    for item in set(candidates):
        if not item.isdecimal():
            continue
        pid = int(item)
        try:
            fd = os.pidfd_open(pid)
        except (OSError, ValueError):
            continue
        try:
            base = Path(f"/proc/{pid}")
            raw = (base / "stat").read_text()
            ppid = int(raw[raw.rfind(")") + 2:].split()[1])
            if ppid == parent and (base / "comm").read_text().strip() == "bluetoothctl" and Path(os.readlink(base / "exe")).name == "bluetoothctl":
                signal.pidfd_send_signal(fd, signal.SIGTERM)
        except (OSError, ValueError, IndexError):
            pass
        finally:
            os.close(fd)
