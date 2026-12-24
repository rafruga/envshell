"""Allowlisted independent session actions. No passwords, sudo, or PAM edits."""
# This entry point is invoked directly by Hyprland, hypridle and EnvSettings.
# Keep utils/socket.py from shadowing the standard library in that execution mode.
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path[:] = [entry for entry in sys.path if Path(entry or ".").resolve() != ROOT / "utils"]
    sys.path.insert(0, str(ROOT))

import argparse
import fcntl
import json
import os
import pwd
import re
import shutil
import subprocess
import tempfile
import time

from utils.settings_store import value as settings_value

ACTIONS = ("lock", "suspend", "logout", "reboot", "poweroff")
TEMPLATE = Path(__file__).resolve().with_name("envshell-hyprlock.conf")
DESKTOP_COMMANDS = {
    "logout": ["hyprshutdown", "--no-fork", "--top-label", "Cerrando sesión…"],
    "reboot": ["hyprshutdown", "--no-fork", "--top-label", "Reiniciando…", "--post-cmd", "systemctl reboot"],
    "poweroff": ["hyprshutdown", "--no-fork", "--top-label", "Apagando…", "--post-cmd", "systemctl poweroff"],
}


def report(message):
    print("EnvShell: " + message, file=sys.stderr)
    try:
        subprocess.run(["notify-send", "EnvShell · Sesión", message],
                       timeout=3, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass


def parse_lock_state(value):
    value = value.strip().lower()
    if value in ("true", "1", "locked"):
        return True
    if value in ("false", "0", "unlocked", "not locked"):
        return False
    match = re.fullmatch(r"(?:session )?locked\s*[:=]\s*(true|false|1|0)", value)
    if match:
        return match[1] in ("true", "1")
    try:
        data = json.loads(value)
        if isinstance(data, dict) and type(data.get("locked")) is bool:
            return data["locked"]
    except ValueError:
        pass
    # Unknown responses are not proof that the session is locked.
    return None


def lock_state():
    try:
        result = subprocess.run(["hyprctl", "locked"], capture_output=True, text=True, timeout=2)
        return parse_lock_state(result.stdout) if result.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def selected_wallpaper():
    cfg = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    try:
        state = json.loads((cfg / "envshell/wallpaper.json").read_text(encoding="utf-8"))
        path = Path(state["wallpaper"])
        if path.is_absolute() and path.is_file() and path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and path.stat().st_size <= 80 * 1024 * 1024:
            return path.resolve()
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def profile():
    config = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "envshell"
    try:
        account = pwd.getpwuid(os.getuid())
        # GECOS holds the local full name, normally the name AccountsService
        # exposes to EnvGreeter. Never interpolate control characters, Pango
        # markup, Hyprlang variables, or syntax into a label.
        raw = account.pw_gecos.split(",", 1)[0].strip() or account.pw_name
        clean = "".join(ch for ch in raw if ch.isalnum() or ch in " ._-'’")
        name = " ".join(clean.split())[:48].strip() or "Usuario"
    except (KeyError, OSError):
        name = "Usuario"
    for candidate in (config / "avatar.png", config / "avatar.jpg",
                      Path.home() / ".face", Path.home() / ".face.icon"):
        try:
            if candidate.is_file() and 0 < candidate.stat().st_size <= 12 * 1024 * 1024:
                # Use magic bytes, not arbitrary data or file extension.
                with candidate.open("rb") as stream:
                    magic = stream.read(12)
                suffix = ".png" if magic.startswith(b"\x89PNG\r\n\x1a\n") else ".jpg" if magic.startswith(b"\xff\xd8\xff") else None
                if suffix:
                    return name, candidate.resolve(), suffix
        except OSError:
            continue
    return name, None, None


def avatar_widget(directory, name, image, suffix):
    if image is not None and suffix in (".png", ".jpg"):
        link = directory / ("avatar" + suffix)
        if re.fullmatch(r"[/A-Za-z0-9_.-]+", str(link)):
            try:
                link.symlink_to(image)
                return f"""image {{
    monitor =
    path = {link}
    size = 76
    rounding = -1
    border_size = 1
    border_color = rgba(255, 255, 255, 0.42)
    position = 0, -88
    halign = center
    valign = center
    zindex = 1
}}"""
            except OSError:
                pass
    initial = next((ch.upper()[:1] for ch in name if ch.isalnum()), "U")
    return f"""shape {{
    monitor =
    size = 76, 76
    rounding = -1
    color = rgba(35, 49, 65, 0.77)
    border_size = 1
    border_color = rgba(255, 255, 255, 0.42)
    position = 0, -88
    halign = center
    valign = center
    zindex = 1
}}
label {{
    monitor =
    text = {initial}
    font_size = 31
    font_family = Adwaita Sans
    color = rgba(245, 248, 254, 1.0)
    position = 0, -88
    halign = center
    valign = center
    zindex = 2
}}"""


def make_config(directory):
    template = TEMPLATE.read_text(encoding="utf-8")
    if not settings_value("Lock.hide-cursor", True):
        template = template.replace("hide_cursor = true", "hide_cursor = false", 1)
    markers = ("@WALLPAPER@", "@AVATAR_WIDGET@", "@DISPLAY_NAME@")
    if any(template.count(marker) != 1 for marker in markers):
        raise RuntimeError("Plantilla de bloqueo inválida")
    wallpaper = selected_wallpaper()
    safe = ""
    if wallpaper is not None:
        link = directory / ("wallpaper" + wallpaper.suffix.lower())
        if re.fullmatch(r"[/A-Za-z0-9_.-]+", str(link)):
            try:
                link.symlink_to(wallpaper)
                safe = str(link)
            except OSError:
                pass
    name, photo, extension = profile()
    config = directory / "lock.conf"
    config.write_text(template.replace("@WALLPAPER@", safe)
                      .replace("@DISPLAY_NAME@", name)
                      .replace("@AVATAR_WIDGET@", avatar_widget(directory, name, photo, extension)),
                      encoding="utf-8")
    config.chmod(0o600)
    return config


def runtime_directory():
    base = Path(os.environ.get("XDG_RUNTIME_DIR", "/run/user/" + str(os.getuid())))
    stat = base.stat()
    if not base.is_dir() or stat.st_uid != os.getuid() or stat.st_mode & 0o022:
        raise RuntimeError("Directorio de sesión no seguro")
    return base


def start_locker(config):
    # A real Wayland session-lock client, with password required immediately.
    return subprocess.Popen(["hyprlock", "--config", str(config), "--grace", "0", "--no-fade-in"],
                            stdin=subprocess.DEVNULL)


def wait_locked(process, deadline):
    while time.monotonic() < deadline:
        if process is not None and process.poll() is not None:
            return False
        if lock_state() is True:
            return True
        time.sleep(0.2)
    return False


def lock_or_suspend(suspend=False):
    if not os.environ.get("WAYLAND_DISPLAY") or not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        raise RuntimeError("No se encontró una sesión Hyprland activa")
    base = runtime_directory()
    fd = os.open(base / "envshell-session-lock.guard",
                 os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if suspend:
                raise RuntimeError("Ya se está gestionando el bloqueo; suspensión cancelada")
            return 0
        state = lock_state()
        if suspend and state is None:
            raise RuntimeError("No se pudo verificar el estado del bloqueo; no se suspendió")
        if state is True:
            if suspend:
                if lock_state() is not True:
                    raise RuntimeError("La sesión ya no está bloqueada")
                subprocess.run(["systemctl", "suspend"], check=True, timeout=30)
            return 0
        with tempfile.TemporaryDirectory(prefix="envshell-lock-", dir=base) as tmp:
            config = make_config(Path(tmp))
            proc = start_locker(config)
            # The helper remains alive until unlock to retain its config and image.
            locked = wait_locked(proc, time.monotonic() + 12)
            if suspend:
                try:
                    if not locked or lock_state() is not True or proc.poll() is not None:
                        raise RuntimeError("Bloqueo no confirmado; no se suspendió")
                    subprocess.run(["systemctl", "suspend"], check=True, timeout=30)
                except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
                    report("Suspensión cancelada: " + str(exc))
                # Don't terminate a locker just because suspension failed.
            elif not locked:
                if proc.poll() is not None:
                    raise RuntimeError("Hyprlock terminó antes de confirmar el bloqueo")
                report("No se pudo verificar el bloqueo. Comprobá la pantalla; el bloqueador no se cerrará automáticamente.")
            result = proc.wait()
            if result:
                raise RuntimeError("Hyprlock terminó con error")
            return 0
    finally:
        os.close(fd)


def run(action):
    if action not in ACTIONS:
        raise ValueError("Acción no autorizada")
    if action in ("lock", "suspend"):
        return lock_or_suspend(action == "suspend")
    # hyprshutdown asks windows to close normally; no force or inhibitor bypass.
    return subprocess.run(DESKTOP_COMMANDS[action], check=True).returncode


def launch(action):
    if action not in ACTIONS:
        raise ValueError("Acción no autorizada")
    return subprocess.Popen([sys.executable, str(Path(__file__).resolve()), action],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=ACTIONS)
    args = parser.parse_args()
    try:
        return run(args.action)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        report(str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
