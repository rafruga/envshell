"""Validated, independent EnvSettings overrides. Original TOML is never rewritten."""
import copy
import json
import os
from pathlib import Path

from utils.atomic_io import atomic_write

DATE_DEFAULT = "%H:%M · %a %d %b"
DATE_FORMATS = {
    DATE_DEFAULT: "23:32 · Dom 20 dic",
    "%H:%M": "23:32",
    "%H:%M · %d/%m/%y": "23:32 · 20/12/26",
    "%H:%M %A %m/%d/%y": "23:32 domingo 12/20/26",
}
SCHEMA = {
    "Panel.Widgets.system-tray.enable": (True, None),
    "Panel.Widgets.system-tray.expandable": (True, None),
    "Panel.Widgets.wifi.enable": (True, None),
    "Panel.Widgets.bluetooth.enable": (True, None),
    "Panel.Widgets.search.enable": (True, None),
    "Panel.Widgets.global-title.enable": (True, None),
    "Panel.Widgets.global-menu.enable": (True, None),
    "Panel.Widgets.date.enable": (True, None),
    "Panel.date-format": (DATE_DEFAULT, tuple(DATE_FORMATS)),
    "Notch.fullscreen-mode": ("hide", ("always", "hide", "osd")),
    "Dock.magnification": (True, None),
    "Dock.autohide": (True, None),
    "Dock.hide-on-fullscreen": (True, None),
    "Dock.show-on-workspace": (True, None),
    "Dock.lazy-time": (1000, (0, 3000)),
    "Dock.size": (1.0, (0.7, 1.5)),
    "Lock.hide-cursor": (True, None),
}

def directory():
    return Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home()/".config"))) / "envshell"

def path():
    return directory() / "settings-overrides.json"

def validate(key, value):
    if key not in SCHEMA:
        raise ValueError("Preferencia desconocida: " + str(key))
    default, bounds = SCHEMA[key]
    if type(default) is bool:
        valid = type(value) is bool
    elif type(default) is str:
        valid = isinstance(value, str) and value in bounds
    elif type(default) is int:
        valid = type(value) is int and bounds[0] <= value <= bounds[1]
    else:
        valid = type(value) in (int, float) and bounds[0] <= value <= bounds[1]
    if not valid:
        raise ValueError("Valor inválido: " + key)
    return value

def read():
    p = path()
    if p.is_symlink():
        raise ValueError("El archivo de preferencias es un enlace simbólico.")
    if not p.exists():
        return {}
    if not p.is_file() or p.stat().st_size > 65536:
        raise ValueError("Archivo de preferencias inválido.")
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Formato de preferencias inválido.")
    return {k: validate(k, v) for k, v in data.items()}

def write(data, expected):
    data = {k: validate(k,v) for k,v in data.items()}
    if read() != expected:
        raise ValueError("Las preferencias cambiaron en otra ventana. Reabrí EnvSettings.")
    def verify():
        if read() != expected:
            raise ValueError("Las preferencias cambiaron mientras se guardaba.")

    payload = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    atomic_write(path(), payload.encode("utf-8"), prefix=".settings-", before_replace=verify)


def value(key, default):
    try:
        return read().get(key, default)
    except (OSError, ValueError):
        return default

def get_nested(data, key, default):
    if key in ("Panel.date-format", "Lock.hide-cursor"):
        # Both are custom behavior, not the upstream's placeholder defaults.
        return default
    current = data
    for bit in key.split("."):
        if not isinstance(current,dict) or bit not in current:
            return default
        current = current[bit]
    try:
        return validate(key,current)
    except ValueError:
        return default

def effective(config, overrides):
    return {k: overrides.get(k, get_nested(config,k,default))
            for k,(default,_) in SCHEMA.items()}

def apply_overrides(config):
    overrides = read()
    if not overrides:
        return config
    result = copy.deepcopy(config)
    for key,val in overrides.items():
        if key.startswith("Lock."):
            continue
        head,*rest = key.split(".")
        target = result.setdefault(head,{})
        for part in rest[:-1]:
            target = target.setdefault(part,{})
        target[rest[-1]] = val
    return result
