"""Desktop metadata and private, dock-only pin overrides for EnvShell."""
from pathlib import Path
import json
import os
import tempfile

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gio, Gtk, GdkPixbuf
from loguru import logger
from utils.app_scope import launch_desktop

try:
    import gi
    gi.require_version("GioUnix", "2.0")
    from gi.repository import GioUnix
    DesktopAppInfo = GioUnix.DesktopAppInfo
except (ImportError, ValueError, AttributeError):
    DesktopAppInfo = getattr(Gio, "DesktopAppInfo", None)

PIN_FILE = Path.home() / ".config/envshell/dock-favorites.json"
THEME = "Papirus-Dark"
# Prefer actual desktop records over guessed executable names.
ALIASES = {
    "zen": ("app.zen_browser.zen", "zen-browser", "zen"),
    "zen-browser": ("app.zen_browser.zen", "zen-browser", "zen"),
    "kitty": ("kitty",),
    "steam": ("steam", "com.valvesoftware.Steam"),
    "discord": ("discord", "com.discordapp.Discord"),
    "thunar": ("thunar", "org.xfce.Thunar"),
    "nautilus": ("org.gnome.Nautilus", "nautilus"),
    "sone": ("io.github.lullabyX.sone", "sone"),
}
SEMANTIC = {
    "org.gnome.nautilus": "system-file-manager",
    "nautilus": "system-file-manager",
    "thunar": "system-file-manager",
    "org.xfce.thunar": "system-file-manager",
    "kitty": "utilities-terminal",
    "alacritty": "utilities-terminal",
}
GENERIC_EXEC = {"flatpak", "electron", "python", "python3", "sh", "bash", "env", "java", "wine"}


def _norm(value):
    value = str(value or "").strip().casefold()
    return value[:-8] if value.endswith(".desktop") else value


class DockPins:
    """Merge native favorites with independent, reversible dock overrides."""
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else PIN_FILE

    def load(self):
        if not self.path.exists():
            return {}
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("pins"), dict):
            raise ValueError("Formato de favoritos inválido")
        for key, entry in data["pins"].items():
            if not isinstance(key, str) or not key:
                raise ValueError("Clase inválida")
            if entry is not None and (not isinstance(entry, dict)
                    or not isinstance(entry.get("desktop_id"), str)
                    or not entry["desktop_id"].endswith(".desktop")):
                raise ValueError("Entrada de favorito inválida")
        return data["pins"]

    def effective(self, native):
        result = {k: v for k, v in (native or {}).items()
                  if isinstance(k, str) and isinstance(v, str)
                  and v.strip() and v.strip().casefold() != "none"}
        try:
            overrides = self.load()
        except (OSError, ValueError) as e:
            logger.warning(f"[Dock] Favoritos locales no legibles: {e}")
            return result
        for key, spec in overrides.items():
            old = next((k for k in result if k.casefold() == key.casefold()), None)
            if spec is None:
                if old is not None:
                    result.pop(old)
            elif old is not None:
                result[old] = spec
            else:
                result[key] = spec
        return result

    def set(self, app, desktop_id=None):
        if not isinstance(app, str) or not app.strip():
            raise ValueError("Clase vacía")
        if desktop_id is not None and (not isinstance(desktop_id, str)
                                        or not desktop_id.endswith(".desktop")):
            raise ValueError("No hay una entrada de aplicación válida")
        # A malformed file is never silently overwritten.
        pins = self.load()
        old = next((k for k in pins if k.casefold() == app.casefold()), app)
        pins[old] = {"desktop_id": desktop_id} if desktop_id is not None else None
        if self.path.is_symlink():
            raise ValueError("Los favoritos son un enlace simbólico")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(prefix=".dock-favorites-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump({"pins": pins}, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
            os.replace(temp, self.path)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)


class DesktopCatalog:
    def __init__(self):
        self.default_theme = Gtk.IconTheme.get_default()
        self.theme = self.default_theme
        if self.default_theme:
            paths = list(self.default_theme.get_search_path())
            if any((Path(p) / THEME / "index.theme").is_file() for p in paths):
                theme = Gtk.IconTheme.new()
                theme.set_search_path(paths)
                theme.set_custom_theme(THEME)
                self.theme = theme
        self._refresh()

    def _refresh(self):
        self.by_id, self.by_class, self.by_exec = {}, {}, {}
        for info in Gio.AppInfo.get_all():
            try:
                desktop_id = info.get_id()
                if not desktop_id:
                    continue
                self.by_id.setdefault(_norm(desktop_id), info)
                get_class = getattr(info, "get_startup_wm_class", None)
                if get_class:
                    key = _norm(get_class())
                    if key:
                        self.by_class.setdefault(key, []).append(info)
                executable = _norm(os.path.basename(info.get_executable() or ""))
                if executable and executable not in GENERIC_EXEC:
                    self.by_exec.setdefault(executable, []).append(info)
            except Exception:
                continue

    def by_desktop_id(self, desktop_id):
        info = self.by_id.get(_norm(desktop_id))
        if info is None and DesktopAppInfo is not None:
            try:
                info = DesktopAppInfo.new(desktop_id)
            except Exception:
                info = None
        return info

    def resolve(self, app):
        key = _norm(app)
        if not key:
            return None
        if key in self.by_id:
            return self.by_id[key]
        for alias in ALIASES.get(key, ()):
            info = self.by_id.get(_norm(alias))
            if info:
                return info
        for index in (self.by_class, self.by_exec):
            matches = index.get(key, ())
            if len(matches) == 1:
                return matches[0]
        # No partial words: e.g. 'gnome' must not resolve to KWallet.
        return None

    def name(self, app, desktop_id=None):
        info = self.by_desktop_id(desktop_id) if desktop_id else self.resolve(app)
        try:
            if info:
                return info.get_display_name() or str(app)
        except Exception:
            pass
        return str(app)

    def icon(self, app, size, desktop_id=None):
        info = self.by_desktop_id(desktop_id) if desktop_id else self.resolve(app)
        gicon = info.get_icon() if info else None
        exact = [str(app), _norm(app)]
        if info and info.get_id():
            exact.insert(0, info.get_id().removesuffix(".desktop"))
        fallback = SEMANTIC.get(_norm(app), "application-x-executable")
        themes = list(dict.fromkeys(t for t in (self.theme, self.default_theme) if t is not None))
        # Zen hotfix v3.1: prefer known installed browser artwork to generic GIcons.
        zen_ids = {
            "zen", "zen-browser", "zen-browser-bin", "zen-icon",
            "app.zen_browser.zen", "io.github.zen_browser.zen",
        }
        ids = {_norm(app), _norm(desktop_id)}
        if info:
            ids.add(_norm(info.get_id()))
        if ids & zen_ids:
            for path in (
                Path("/usr/share/icons/Papirus/64x64/apps/zen-browser.svg"),
                Path("/usr/share/icons/Papirus/64x64/apps/zen-icon.svg"),
            ):
                try:
                    if path.is_file():
                        return GdkPixbuf.Pixbuf.new_from_file_at_scale(
                            str(path), size, size, True
                        )
                except Exception:
                    pass
            for theme in themes:
                try:
                    if theme.has_icon("zen-browser"):
                        return theme.load_icon(
                            "zen-browser", size, Gtk.IconLookupFlags.FORCE_SIZE
                        )
                except Exception:
                    pass
            try:
                path = Path("/usr/share/icons/hicolor/128x128/apps/zen-browser.png")
                if path.is_file():
                    return GdkPixbuf.Pixbuf.new_from_file_at_scale(
                        str(path), size, size, True
                    )
            except Exception:
                pass
        # Try real icon from desktop entry before semantic/generic fallback.
        for theme in themes:
            if gicon is not None:
                try:
                    item = theme.lookup_by_gicon(gicon, size, Gtk.IconLookupFlags.FORCE_SIZE)
                    if item:
                        return item.load_icon()
                except Exception:
                    pass
            for value in exact:
                if not value:
                    continue
                try:
                    if theme.has_icon(value):
                        return theme.load_icon(value, size, Gtk.IconLookupFlags.FORCE_SIZE)
                except Exception:
                    pass
        for name in (fallback, "application-x-executable", "application-x-generic"):
            for theme in themes:
                try:
                    return theme.load_icon(name, size, Gtk.IconLookupFlags.FORCE_SIZE)
                except Exception:
                    pass
        return None

    def launch(self, app, desktop_id=None):
        info = self.by_desktop_id(desktop_id) if desktop_id else self.resolve(app)
        if not info:
            raise ValueError(f"No se encontró la entrada de escritorio de {app}")
        launch_desktop(info)
