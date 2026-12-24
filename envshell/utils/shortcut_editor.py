"""Edit only recognized, direct EnvShell command bindings in Hyprland Lua."""
import json
import os
from pathlib import Path
import re
import stat
import subprocess
from utils.personalization_store import atomic

NAMES = {"Launcher.Toggle":"EnvLight", "ToggleControlCenter":"Centro de control",
         "ToggleNotifications":"Notificaciones", "ToggleClipboard":"Portapapeles",
         "ToggleWallpapers":"Fondos de pantalla", "ToggleEmojis":"Emojis",
         "ScreenshotRegion":"Captura de región", "ScreenshotFullscreen":"Captura completa",
         "ToggleRecording":"Grabación", "ToggleSession":"Energía y sesión"}
MASKS = {"SUPER":64, "SHIFT":1, "CONTROL":4, "ALT":8}
KEYS = {**{chr(i):chr(i) for i in range(65,91)}, **{f"F{i}":f"F{i}" for i in range(1,13)},
        "SPACE":"Space", "PRINT":"Print", "PERIOD":"period", "COMMA":"comma",
        "HOME":"Home", "END":"End", "INSERT":"Insert", "DELETE":"Delete"}
BIND = re.compile(r'(?m)^(?P<indent>[ \t]*)hl\.bind\(\s*(?P<expr>(?:mainMod\s*\.\.\s*)?"[^"\n]+")\s*,\s*hl\.dsp\.exec_cmd\("(?P<cmd>busctl --user (?:--timeout=3s )?call org\.envshell\.(?P<bus>Panel|Launcher) /org/envshell/(?P=bus) org\.envshell\.(?P=bus) (?P<method>[A-Za-z]+))"\)\s*\)[ \t]*(?:--[^\n]*)?$')
MAIN = re.compile(r'(?m)^\s*local\s+mainMod\s*=\s*"SUPER"\s*(?:--[^\n]*)?$')

def path():
    return Path(os.environ.get("XDG_CONFIG_HOME",Path.home()/".config"))/"hypr/config/binds.lua"

def parse_combo(combo):
    parts = [x.strip().upper() for x in combo.split("+")]
    if not parts or any(not p for p in parts): raise ValueError("Usá un formato como Super + Shift + F8.")
    mods = ["CONTROL" if x == "CTRL" else x for x in parts[:-1]]
    if any(x not in MASKS for x in mods) or len(set(mods)) != len(mods) or parts[-1] not in KEYS:
        raise ValueError("Usá Super, Ctrl, Shift o Alt y una letra, F1–F12, Space o Print.")
    if not mods and parts[-1] != "PRINT":
        raise ValueError("Es obligatorio un modificador, salvo Print.")
    if "SUPER" not in mods and parts[-1] != "PRINT":
        raise ValueError("Este editor reserva los accesos a combinaciones con Super.")
    return sum(MASKS[x] for x in mods), KEYS[parts[-1]]

def expr(combo):
    mask, key = parse_combo(combo)
    # Reuse mainMod, not a second independent Super assignment.
    rest = " + ".join([k for k,v in MASKS.items() if k != "SUPER" and mask & v] + [key])
    return ('mainMod .. " + '+rest+'"') if mask & 64 else '"'+rest+'"'

def entries(text):
    if len(MAIN.findall(text)) != 1: raise ValueError("mainMod debe estar definido una sola vez como SUPER.")
    result = {}
    duplicate = set()
    for match in BIND.finditer(text):
        method = match["method"] if match["bus"] == "Panel" else "Launcher."+match["method"]
        if method not in NAMES: continue
        combo = match["expr"].replace("mainMod","SUPER").replace("..","").replace('"',"").strip()
        try: parse_combo(combo)
        except ValueError: continue
        if method in result: duplicate.add(method)
        result[method] = (combo, match)
    return {k:v for k,v in result.items() if k not in duplicate}

def read_text():
    p = path()
    if p.is_symlink() or not p.is_file() or p.stat().st_size > 1024*1024:
        raise ValueError("binds.lua no es un archivo local editable.")
    return p.read_text()

def run(args):
    p = subprocess.run(["hyprctl", *args], capture_output=True,text=True,timeout=5,check=True)
    return p.stdout

def live_binds():
    data = json.loads(run(["-j","binds"]))
    if not isinstance(data,list) or not data or any(not isinstance(x,dict) or type(x.get("modmask")) is not int or "key" not in x or "keycode" not in x for x in data):
        raise ValueError("Hyprland no devolvió una lista de atajos verificable.")
    return data

def occupied(live, combo, codes=()):
    mask,key = parse_combo(combo)
    return [b for b in live if (b.get("modmask")==mask or b.get("ignore_mods") is True or b.get("ignoremods") is True) and
            (str(b.get("key","")).casefold()==key.casefold() or b.get("keycode") in codes)]

def reload_checked():
    run(["reload"])
    errors = run(["configerrors"]).strip()
    if errors and errors.lower() != "ok": raise RuntimeError("Hyprland informa errores: "+errors[:300])

def update(method, combo, expected, codes):
    p = path()
    current = read_text()
    if current != expected: raise ValueError("binds.lua cambió. Reabrí EnvSettings.")
    rows = entries(current)
    if method not in rows: raise ValueError("El atajo no se pudo identificar de forma única.")
    old, match = rows[method]
    if parse_combo(old) == parse_combo(combo): return current
    live = live_binds()
    oldmask, oldkey = parse_combo(old)
    existing = [b for b in live if b.get("modmask")==oldmask and str(b.get("key")).casefold()==oldkey.casefold() and b.get("arg")==match["cmd"]]
    if len(existing)!=1: raise ValueError("El atajo actual no coincide con la sesión. Recargá Hyprland primero.")
    if not codes: raise ValueError("No se pudo verificar la tecla física; elegí otra.")
    if occupied(live, combo, codes): raise ValueError("Esa combinación ya está ocupada.")
    changed = current[:match.start("expr")] + expr(combo) + current[match.end("expr"):]
    state = Path(os.environ.get("XDG_STATE_HOME",Path.home()/".local/state"))/"envshell/shortcut-editor"
    # Keep the original and the latest pre-edit backup for manual recovery.
    first = state/"binds.original.lua"
    if not first.exists(): atomic(first,current.encode())
    atomic(state/"binds.previous.lua",current.encode())
    mode = stat.S_IMODE(p.stat().st_mode)
    if read_text()!=current: raise ValueError("binds.lua cambió antes de guardar.")
    atomic(p,changed.encode(),mode)
    try:
        reload_checked()
        new = [b for b in occupied(live_binds(),combo,codes) if b.get("arg")==match["cmd"]]
        if len(new)!=1 or len(occupied(live_binds(),combo,codes))!=1:
            raise RuntimeError("No se pudo verificar el nuevo atajo o existe un conflicto.")
    except Exception:
        if read_text() == changed:
            atomic(p,current.encode(),mode)
            reload_checked()
        raise
    return changed
