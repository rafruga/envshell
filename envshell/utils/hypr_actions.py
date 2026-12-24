"""Dispatch actions using Hyprland 0.57 Lua, without shell interpolation."""
import re
import subprocess
import threading
from loguru import logger

ADDRESS = re.compile(r"0x[0-9a-fA-F]+")

def lua_string(value):
    # Lua accepts three-digit decimal escapes for control bytes; no JSON
    # unicode escapes or shell quoting are needed for an argv element.
    return '"' + ''.join(
        ('\\' + c) if c in ('\\', '"') else
        ('\\%03d' % ord(c)) if ord(c) < 32 or ord(c) == 127 else c
        for c in value) + '"'

def dispatch(expression):
    def worker():
        try:
            p = subprocess.run(["hyprctl", "eval", "hl.dispatch(" + expression + ")"],
                               capture_output=True, text=True, timeout=3, check=False)
            if p.returncode or p.stdout.strip().lower() != "ok":
                logger.warning("[Hyprland] Acción no confirmada: {}", expression.split("(")[0])
        except (OSError, subprocess.SubprocessError):
            logger.warning("[Hyprland] No se pudo ejecutar la acción")
    threading.Thread(target=worker, daemon=True).start()

def window(action, address):
    if action not in ("focuswindow", "closewindow") or not ADDRESS.fullmatch(str(address)):
        return False
    fn = "focus" if action == "focuswindow" else "window.close"
    dispatch("hl.dsp." + fn + "({ window = " + lua_string("address:" + address) + " })")
    return True

def launch(command):
    if not isinstance(command, str) or not command.strip() or "\0" in command:
        return False
    dispatch("hl.dsp.exec_cmd(" + lua_string(command) + ")")
    return True
