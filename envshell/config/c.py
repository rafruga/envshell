# Modified for the independent Rafruwu EnvShell adaptation (2026). See repository NOTICE and CREDITS.md; original notices retained.
from .conf import Config
from utils.gi_compat import Gio
from fabric.utils import get_relative_path
import tomllib
import json
import os
import copy
import math
import re
import tempfile
from pathlib import Path
from gi.repository import GLib
from loguru import logger
from utils.settings_store import apply_overrides


app_list = {
    "NotFOUND": "/run/current-system/sw/share/icons/WhiteSur-dark/apps/scalable/abrt.svg",
}

c = Config()

def load_config(config, target):
    # Autohide
    for k, v in config["Window"].get("autohide", {}).get("class", {}).items():
        if v is True: target.window_rule(is_wmclass=k, rule="autohide-panel")
    for k, v in config["Window"].get("autohide", {}).get("title", {}).items():
        if v is True: target.window_rule(is_title=k, rule="autohide-panel")
    # Rename
    for k, v in config["Window"].get("rename", {}).get("class", {}).items():
        target.window_rename(from_wmclass=k, to_wmclass=v)
    #for k, v in config["Window"].get("rename", {}).get("title", {}).items():
    #    target.window_rename(from_title=k, to_wmclass=v)
    # Ignore
    for k, v in config["Window"].get("ignore", {}).get("class", {}).items():
        if v == True:
            target.window_rule(is_wmclass=k, rule="ignore")
    for k, v in config["Window"].get("ignore", {}).get("title", {}).items():
        if v == True:
            target.window_rule(is_title=k, rule="ignore")
    # Dock
    for k, v in config["Dock"].get("pinned", {}).items():
        target.pin_window(wmclass=k, command=v)
    # Apps
    for k, v in config["Window"].get("translate", {}).get("class", {}).items():
        target.window_rule(from_wmclass=k, to_title=v)

    # Workspace
    for k, v in config["Workspace"]["ignore"]["id"].items():
        if v == True:
            target.workspace_rule(is_id=int(k), rule="ignore")

    # Shell

    target.shell_rule(rule="about-window-width", value=config["Shell"]["about"].get("width", 250))
    target.shell_rule(rule="about-window-height", value=config["Shell"]["about"].get("height", 355))
    target.shell_rule(rule="about-window-resizable", value=config["Shell"]["about"].get("resizable", False))
    target.shell_rule(rule="about-computer-label", value=config["Shell"]["about"].get("computer-label", "Env Shell"))
    target.shell_rule(rule="about-computer-caption", value=config["Shell"]["about"].get("computer-caption", "ESH, 2024"))
    target.shell_rule(rule="about-more-info", value=config["Shell"]["about"].get("more-info", "https://github.com/E3nviction/envshell"))

    env_menu_option_labels = {}
    for num, se in config["Shell"].get("env-menu", {}).get("options", {}).items():
        env_menu_option_labels[se.get("label", "")] = [se.get("on-click", ""), se.get("keybind", "")]

    target.shell_rule(rule="panel-env-menu-option-settings-on-click", value=config["Shell"]["env-menu"].get("settings", {}).get("on-click", "hyprctl dispatch settings"))
    target.shell_rule(rule="panel-env-menu-option-store-label", value=config["Shell"]["env-menu"].get("store", {}).get("label", "Nix Store..."))
    target.shell_rule(rule="panel-env-menu-option-store-on-click", value=config["Shell"]["env-menu"].get("store", {}).get("on-click", "xdg-open https://search.nixos.org/packages"))


    i = 0
    for k, v in env_menu_option_labels.items():
        target.shell_rule(rule=f"panel-env-menu-option-{i+1}-label", value=k)
        target.shell_rule(rule=f"panel-env-menu-option-{i+1}-on-click", value=v[0])
        if len(v) > 1:
            target.shell_rule(rule=f"panel-env-menu-option-{i+1}-keybind", value=v[1])
        i += 1

def write_config(config, config_to_write):
    """Merge into a private snapshot, never into the canonical defaults."""
    for key, value in config.items():
        if isinstance(value, dict):
            node = config_to_write.get(key)
            if not isinstance(node, dict):
                node = {}
                config_to_write[key] = node
            write_config(value, node)
        else:
            config_to_write[key] = copy.deepcopy(value)
    return config_to_write


config_location = os.path.join(os.path.expanduser("~"), ".config")
_base = Path(config_location) / "envshell"
default_config = {}
config = {}


def read_toml(path):
    with open(path, "rb") as f:
        return tomllib.load(f)


def _create_once(path, data):
    """Publish a whole file without replacing an existing user file."""
    if path.exists() or path.is_symlink():
        return
    fd, temporary = tempfile.mkstemp(prefix=".envshell-init-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            pass  # Panel and Dock may initialize simultaneously.
    finally:
        os.unlink(temporary)


def initialize_files():
    _base.mkdir(parents=True, exist_ok=True)
    _create_once(_base / "config.toml", Path(get_relative_path("example_config.toml")).read_bytes())
    _create_once(_base / "style.css", b"")
    _create_once(_base / "envctl.toml", b"")
    # The built-in extensions source is a directory, not a regular file.
    extensions = Path(get_relative_path("extensions"))
    if extensions.is_dir() and not (_base / "extensions").exists():
        # Copy individual missing files without overwriting any existing ones.
        for source in extensions.rglob("*"):
            if source.is_file() and not source.is_symlink() and "__pycache__" not in source.parts:
                target = _base / "extensions" / source.relative_to(extensions)
                target.parent.mkdir(parents=True, exist_ok=True)
                _create_once(target, source.read_bytes())


def _validate_shape(candidate, reference, prefix=""):
    # Guard keys consumed at runtime against scalar/table and primitive type mismatch.
    for key, expected in reference.items():
        if key not in candidate:
            continue
        value = candidate[key]
        name = prefix + key
        if isinstance(expected, dict):
            if not isinstance(value, dict):
                raise ValueError("Tabla inválida: " + name)
            _validate_shape(value, expected, name + ".")
        elif type(expected) is bool:
            if type(value) is not bool: raise ValueError("Booleano inválido: " + name)
        elif type(expected) in (int, float):
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError("Número inválido: " + name)
        elif isinstance(expected, (str, list)) and not isinstance(value, type(expected)):
            raise ValueError("Tipo inválido: " + name)
    # Invalid regular expressions otherwise crash later during application switches.
    for table in (candidate.get("Window", {}).get("translate", {}).get("class", {}),
                  candidate.get("Window", {}).get("rename", {}).get("class", {})) if not prefix else ():
        if not isinstance(table, dict):
            raise ValueError("Reglas de ventana inválidas")
        for pattern in table:
            re.compile(pattern)


def _publish(snapshot):
    global config
    _validate_shape(snapshot, default_config)
    new = Config()
    load_config(snapshot, new)
    new._private_config = snapshot
    # Retain the shared c object imported by all modules, but replace its rule sets.
    c._config = new._config
    c._private_config = snapshot
    config = snapshot


def load_default_config():
    global default_config
    default_config = read_toml(get_relative_path("default_config.toml"))
    _publish(copy.deepcopy(default_config))


def _external_path(value, parent):
    path = Path(os.path.expanduser(value))
    return path if path.is_absolute() else parent / path


def _compiled(snapshot):
    path = Path(get_relative_path("latest_compiled_config.json"))
    if path.is_symlink():
        raise OSError("El archivo compilado es un enlace simbólico")
    fd, tmp = tempfile.mkstemp(prefix=".compiled-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(snapshot, f, indent=4, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def load_config_file(verbose: bool=True, verbose_extensions: bool=False) -> None:
    if verbose:
        logger.info("[Main] Applying Config")
    candidate = copy.deepcopy(default_config)
    try:
        for path in (_base / "config.toml", _base / "envctl.toml"):
            if path.exists():
                write_config(read_toml(path), candidate)
        includes = candidate.get("General", {}).get("include") or []
        for name in includes:
            write_config(read_toml(_external_path(name, _base)), candidate)
        # As previously, unavailable optional extensions must not disable the shell.
        for entry in candidate.get("EnvLight", {}).get("load-extensions") or []:
            if entry.startswith("extension-folder://"):
                folder = _external_path(entry.removeprefix("extension-folder://"), _base / "extensions")
                paths = sorted(folder.glob("*.ext")) if folder.is_dir() else []
            elif entry.startswith("extension://"):
                value = entry.removeprefix("extension://")
                path = _external_path(value, _base / "extensions")
                paths = [path if path.suffix == ".ext" else Path(str(path)+".ext")]
            else:
                continue
            for path in paths:
                try:
                    extended = write_config(read_toml(path), copy.deepcopy(candidate))
                    _validate_shape(extended, default_config)
                    candidate = extended
                except (OSError, ValueError, TypeError, AttributeError, re.error):
                    if verbose_extensions:
                        logger.warning("[Config] Extensión no disponible o inválida")
        try:
            candidate = apply_overrides(candidate)
        except (OSError, ValueError, TypeError, AttributeError):
            logger.warning("[EnvSettings] Preferencias inválidas; se conserva la configuración TOML")
        _publish(candidate)
    except (OSError, ValueError, TypeError, AttributeError, KeyError, re.error):
        logger.warning("[Config] Recarga rechazada; se conserva la última configuración válida")
    try:
        _compiled(config)
    except (OSError, ValueError, TypeError):
        logger.warning("[Config] No se pudo publicar la configuración compilada")


load_default_config()
try:
    initialize_files()
except OSError:
    logger.warning("[Config] No se pudieron preparar archivos iniciales")
load_config_file()

# Multiple filesystem events can describe one editor save.
_pending_reload = 0
def reload_later(*_):
    global _pending_reload
    if _pending_reload:
        GLib.source_remove(_pending_reload)
    _pending_reload = GLib.timeout_add(160, flush_reload)

def flush_reload():
    global _pending_reload
    _pending_reload = 0
    load_config_file(verbose=False)
    return False

# Watch the directory so atomic saves/replaces continue to be observed.
_monitor = None
def on_config_changed(_monitor, file, other, _event):
    if any(item is not None and item.get_basename() in ("config.toml", "envctl.toml")
           for item in (file, other)):
        reload_later()

try:
    _monitor = Gio.File.new_for_path(str(_base)).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
    _monitor.connect("changed", on_config_changed)
except (GLib.Error, OSError):
    logger.warning("[Config] No se pudieron observar las preferencias")
