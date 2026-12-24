"""Apply the appearance overlay live; the personal CSS is never rewritten."""
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk
from utils import appearance_store as store
from utils.appearance_css import generate
from loguru import logger

class AppearanceProvider:
    def __init__(self, screen=None):
        self.screen = screen or Gdk.Screen.get_default()
        self.provider = None
        self.last_css = None

    def update(self, values, transparent=True):
        data = generate(values, transparent)
        if data == self.last_css:
            return
        if self.screen is None:
            raise ValueError("No se encontró pantalla GTK.")
        # Parse the new provider first; a rejected style never destroys the previous one.
        provider = Gtk.CssProvider()
        errors = []
        handler = provider.connect("parsing-error", lambda _p, _section, error: errors.append(str(error)))
        try:
            provider.load_from_data(data.encode("utf-8"))
        finally:
            provider.disconnect(handler)
        if errors:
            raise ValueError("CSS de apariencia inválido: " + errors[0])
        if self.provider is not None:
            Gtk.StyleContext.remove_provider_for_screen(self.screen, self.provider)
        Gtk.StyleContext.add_provider_for_screen(self.screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        self.provider, self.last_css = provider, data

    def close(self):
        if self.provider is not None:
            Gtk.StyleContext.remove_provider_for_screen(self.screen, self.provider)
            self.provider = None
            self.last_css = None

class LiveAppearance:
    def __init__(self, transparent):
        self.transparent = transparent
        self.styles = AppearanceProvider()
        self.monitor = None
        self.pending = 0
        try:
            store.directory().mkdir(parents=True, exist_ok=True)
            self.monitor = Gio.File.new_for_path(str(store.directory())).monitor_directory(
                Gio.FileMonitorFlags.WATCH_MOVES, None)
            self.monitor.connect("changed", self.changed)
        except (OSError, GLib.Error) as exc:
            logger.warning(f"[Appearance] No se pudo vigilar preferencias: {exc}")
        self.reload()

    def changed(self, _monitor, file, other, _event):
        if not any(item is not None and item.get_basename() == store.path().name for item in (file, other)):
            return
        if self.pending:
            GLib.source_remove(self.pending)
        self.pending = GLib.timeout_add(130, self._flush)

    def _flush(self):
        self.pending = 0
        return self.reload()

    def reload(self):
        if self.pending:
            GLib.source_remove(self.pending)
            self.pending = 0
        try:
            self.styles.update(store.read(), bool(self.transparent()))
        except (OSError, ValueError, GLib.Error) as exc:
            logger.warning(f"[Appearance] Se conserva el material anterior: {exc}")
        return False
