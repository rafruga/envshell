"""Independent, opt-in desktop personalization preferences."""
import json
from utils.atomic_io import atomic_write
from pathlib import Path
from utils.settings_store import directory

DEFAULTS = dict(mode="off", folder="", interval=30, day="", night="", dawn=7, dusk=19,
                downloads=False, trash=False)

def path():
    return directory() / "personalization.json"

def validate(values):
    if not isinstance(values, dict) or set(values) != set(DEFAULTS):
        raise ValueError("Formato de personalización inválido.")
    if values["mode"] not in ("off", "rotate", "daynight"):
        raise ValueError("Modo inválido.")
    for key in ("folder", "day", "night"):
        p = values[key]
        if not isinstance(p, str) or len(p) > 4096 or (p and (not Path(p).is_absolute() or "\0" in p)):
            raise ValueError("Ruta inválida.")
    for key in ("downloads", "trash"):
        if type(values[key]) is not bool:
            raise ValueError("Opción inválida.")
    for key, lo, hi in (("interval", 5, 1440), ("dawn", 0, 23), ("dusk", 0, 23)):
        if type(values[key]) is not int or not lo <= values[key] <= hi:
            raise ValueError("Horario o intervalo inválido.")
    if values["dawn"] >= values["dusk"]:
        raise ValueError("El comienzo del día debe preceder al de la noche.")
    return dict(values)

def read():
    p = path()
    if p.is_symlink(): raise ValueError("La configuración es un enlace.")
    if not p.exists(): return DEFAULTS.copy()
    if not p.is_file() or p.stat().st_size > 24000: raise ValueError("Configuración inválida.")
    data = json.loads(p.read_text())
    if not isinstance(data, dict) or data.get("version") != 1 or set(data) != {"version","values"}:
        raise ValueError("Versión de personalización incompatible.")
    return validate(data["values"])

def atomic(p, data, mode=0o600):
    """Compatibility wrapper for the shortcut and profile editors."""
    atomic_write(p, data, mode=mode)


def write(values, expected):
    values = validate(values)
    if read() != expected: raise ValueError("Las preferencias cambiaron. Reabrí EnvSettings.")
    atomic(path(), (json.dumps({"version":1,"values":values}, indent=2,ensure_ascii=False)+"\n").encode())
    return values
