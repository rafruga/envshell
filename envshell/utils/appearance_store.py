"""Versioned, validated appearance overrides. No changes to existing preferences or CSS."""
import json
from utils.atomic_io import atomic_write

from utils.settings_store import directory

SURFACES = {
    "panel": ("Barra superior", "#env-panel"),
    "dock": ("Dock", "#dock-box"),
    "controls": ("Centro de control", "#control-center-menu #control-center-widgets.cc-surface"),
    "control_cards": ("Tarjetas del centro de control", "#control-center-menu .cc-card, #control-center-menu .cc-group"),
    "popups": ("EnvLight y menús", "#env-light .env-light-surface, #dropdown-options, #env-session .session-surface, #about-menu, menu, menu.env-dock-context, #envshell-osd"),
    "notifications": ("Notificaciones", "#env-noti-center .env-noti-surface, .env-toast"),
    "settings": ("EnvSettings", ".settings-window:not(.opaque)"),
}
OPACITIES = (0, *range(20, 101, 5))

def opacity_options(key):
    return (0, *range(5, 51, 5)) if key == "control_cards" else OPACITIES
FONTS = {"actual": "Actual", "adwaita": "Adwaita Sans", "noto": "Noto Sans", "inter": "Inter"}
ACCENTS = {"actual": ("Actual", None, None), "blue": ("Azul sereno", "#5277a9", "#c3daff"),
           "cyan": ("Turquesa", "#387f8a", "#bdebf2"), "violet": ("Violeta", "#835d9d", "#e7d1fa"),
           "rose": ("Rosa suave", "#9c5776", "#ffd5e6"), "green": ("Verde salvia", "#637a50", "#d7ebc1"),
           "graphite": ("Grafito", "#626976", "#e0e4eb")}
MOTIONS = {"actual": ("Actual", None), "fast": ("Rápida", (75, 110)),
           "balanced": ("Equilibrada", (120, 180)), "soft": ("Suave", (180, 240)),
           "off": ("Sin microtransiciones", (0, 0))}
SCALES = (90, 95, 100, 105, 110, 115)
DEFAULTS = {**{key: 0 for key in SURFACES}, "accent": "actual", "font": "actual",
            "text_scale": 100, "motion": "actual"}
PRESETS = {
    "actual": {key: 0 for key in SURFACES},
    "light": dict(zip(SURFACES, (25, 30, 25, 10, 35, 40, 50))),
    "balanced": dict(zip(SURFACES, (35, 40, 40, 15, 60, 65, 70))),
    "deep": dict(zip(SURFACES, (50, 55, 65, 25, 75, 80, 85))),
    "opaque": {**dict.fromkeys(SURFACES, 100), "control_cards": 20},
}
PRESET_LABELS = {"actual": "Frost · material base", "light": "Cristal ligero",
                 "balanced": "Cristal equilibrado", "deep": "Cristal profundo", "opaque": "Opaco"}

def path():
    return directory() / "appearance.json"

def validate(values):
    if not isinstance(values, dict) or set(values) - set(DEFAULTS):
        raise ValueError("Preferencias de apariencia desconocidas.")
    result = {**DEFAULTS, **values}
    for key in SURFACES:
        if type(result[key]) is not int or result[key] not in opacity_options(key):
            raise ValueError(f"Opacidad inválida: {key}")
    if type(result["text_scale"]) is not int or result["text_scale"] not in SCALES:
        raise ValueError("Escala de texto inválida.")
    for key, choices in (("accent", ACCENTS), ("font", FONTS), ("motion", MOTIONS)):
        if type(result[key]) is not str or result[key] not in choices:
            raise ValueError(f"Opción inválida: {key}")
    return result

def read():
    p = path()
    if p.is_symlink():
        raise ValueError("appearance.json es un enlace simbólico.")
    if not p.exists():
        return DEFAULTS.copy()
    if not p.is_file() or p.stat().st_size > 8192:
        raise ValueError("Archivo de apariencia inválido.")
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError("Versión de apariencia incompatible.")
    if set(data) != {"version", "values"}:
        raise ValueError("Formato de apariencia inválido.")
    return validate(data["values"])

def write(values, expected):
    values = validate(values)
    if read() != expected:
        raise ValueError("La apariencia cambió en otra ventana. Reabrí EnvSettings.")
    def verify():
        if read() != expected:
            raise ValueError("La apariencia cambió mientras se guardaba.")

    payload = json.dumps({"version": 1, "values": values}, indent=2, allow_nan=False) + "\n"
    atomic_write(path(), payload.encode("utf-8"), prefix=".appearance-", before_replace=verify)
    return values
