"""Pure policy for EnvGame. No compositor writes or global tuning."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import tempfile

STEAM = re.compile(r"steam_app_[1-9][0-9]{0,15}", re.I)
MODES = ("auto", "on", "off")
DEFAULTS = {
    "steam_auto": True, "quiet": True, "hide_dock": True,
    "reduce_motion": True, "classes": [],
}

def profile_path():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home()/".config") / "envshell" / "game.json"

def validate_class(value):
    if not isinstance(value, str) or not value.strip() or len(value)>160 or any(ord(c)<32 for c in value):
        raise ValueError("Clase de ventana inválida")
    return value.strip().casefold()

def validate_profile(value):
    if not isinstance(value, dict) or set(value)-set(DEFAULTS):
        raise ValueError("Configuración de EnvGame inválida")
    result = dict(DEFAULTS)
    for k in DEFAULTS:
        if k == "classes":
            classes = value.get(k, [])
            if not isinstance(classes, list) or len(classes)>100:
                raise ValueError("Máximo 100 clases de ventana")
            result[k]=sorted(set(validate_class(v) for v in classes))
        else:
            v=value.get(k,DEFAULTS[k])
            if type(v) is not bool:
                raise ValueError(f"{k}: se esperaba true/false")
            result[k]=v
    return result

def read_profile(path=None):
    path=path or profile_path()
    if path.is_symlink():
        raise ValueError("game.json no debe ser un enlace simbólico")
    try:
        with path.open("rb") as f:
            raw=f.read(65537)
    except FileNotFoundError:
        return validate_profile({})
    if len(raw)>65536:
        raise ValueError("game.json demasiado grande")
    return validate_profile(json.loads(raw))

def write_profile(value, path=None):
    path=path or profile_path()
    value=validate_profile(value)
    if path.is_symlink():
        raise ValueError("game.json no debe ser un enlace simbólico")
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=".game-",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(value,f,indent=2,ensure_ascii=False)
            f.write("\n")
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def detect(window, profile):
    if not isinstance(window,dict):
        raise ValueError("Respuesta de Hyprland inválida")
    if not window or window.get("mapped") is False or window.get("hidden") is True:
        return ""
    for key in ("class","initialClass"):
        raw=window.get(key)
        if not isinstance(raw,str): continue
        name=raw.casefold()
        if name in profile["classes"] or (profile["steam_auto"] and STEAM.fullmatch(name)):
            return name
    return ""

@dataclass(frozen=True)
class State:
    mode: str = "auto"
    active: bool = False
    hide_dock: bool = False
    quiet: bool = False
    reduce_motion: bool = False
    game: str = ""
    reason: str = "Panel no disponible"

    def tuple(self):
        return (self.mode,self.active,self.hide_dock,self.quiet,self.reduce_motion,self.game,self.reason)

def policy(mode, match, profile):
    if mode not in MODES:
        raise ValueError("Modo inválido")
    active = mode=="on" or (mode=="auto" and bool(match))
    reason = "Manual" if mode=="on" else "Desactivado manualmente" if mode=="off" else "Juego detectado" if match else "Sin juego enfocado"
    return State(mode,active,active and profile["hide_dock"],active and profile["quiet"],
                 active and profile["reduce_motion"],match if active and mode=="auto" else "",reason)
