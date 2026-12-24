# Modified for the independent Rafruwu EnvShell adaptation (2026). See repository NOTICE and CREDITS.md; original notices retained.
"""EnvLight: desktop app lookup, safe arithmetic, and web shortcuts."""
import ast
import math
import operator
import threading
import subprocess
from utils.app_scope import launch_desktop, spawn_scoped
import shutil
import time
from collections import OrderedDict
from pathlib import Path
import unicodedata
from urllib.parse import quote
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gio, GLib, Gdk, Gtk, Pango, GtkLayerShell, GdkPixbuf
from fabric.widgets.wayland import WaylandWindow as Window
from loguru import logger
from config.c import c
from .clipboard_history import ClipboardHistory
from . import picker_data as pickers
from .envspace import EnvSpace
from utils.screenshots import notify
from utils.memory_runtime import LatestImages, trim_images, MIB

EXTRA_MODES = ("windows", "wallpapers", "emojis")
GRID_MODES = ("wallpapers", "emojis")
# Fixed geometry across all modes; only the grid column count varies.
VIEW_WIDTH, VIEW_HEIGHT = 760, 400
LAYOUTS = {mode: (VIEW_WIDTH, VIEW_HEIGHT, cols) for mode, cols in
           (("apps", 1), ("windows", 1), ("clipboard", 1), ("wallpapers", 3), ("emojis", 8))}
MODE_TABS = (("apps", "Apps"), ("windows", "Ventanas"),
             ("wallpapers", "Fondos"), ("emojis", "Emojis"),
             ("clipboard", "Historial"))
LABELS = {
    "windows": ("Ventanas", "Buscar ventanas…"),
    "wallpapers": ("Fondos de pantalla", "Buscar fondos o pegar ruta…"),
    "emojis": ("Emojis", "Buscar emojis…"),
}

BUS_NAME = "org.envshell.Launcher"
BUS_PATH = "/org/envshell/Launcher"
BUS_XML = '<node><interface name="org.envshell.Launcher"><method name="Toggle"/></interface></node>'
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
       ast.Mod: operator.mod, ast.Pow: operator.pow}


def calculate(expression):
    if not expression or len(expression) > 180:
        raise ValueError("Expresión inválida")
    tree = ast.parse(expression, mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 60:
        raise ValueError("Expresión demasiado larga")

    def check(n):
        if type(n) not in (int, float) or abs(n) > 1e100 or not math.isfinite(n):
            raise ValueError("Resultado fuera de rango")
        return n

    def visit(node):
        if isinstance(node, ast.Constant):
            return check(node.value)
        if isinstance(node, ast.UnaryOp) and type(node.op) in (ast.UAdd, ast.USub):
            return check(visit(node.operand) * (-1 if isinstance(node.op, ast.USub) else 1))
        if isinstance(node, ast.BinOp) and type(node.op) in OPS:
            a, b = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Pow) and abs(b) > 100:
                raise ValueError("Exponente demasiado grande")
            return check(OPS[type(node.op)](a, b))
        raise ValueError("Solo operaciones numéricas")

    result = visit(tree.body)
    return str(result) if isinstance(result, int) else format(result, ".12g")


def normalize(value):
    return "".join(ch for ch in unicodedata.normalize("NFKD", value or "").casefold()
                   if not unicodedata.combining(ch))


def rank(app, query):
    name = normalize(app.get_display_name())
    fields = " ".join(normalize(value) for value in
                      (app.get_name(), app.get_description(), app.get_executable(), app.get_id()))
    if not query:
        return (3, name)
    if not all(word in name or word in fields for word in query.split()):
        return None
    return (0 if name == query else 1 if name.startswith(query) else
            2 if query in name else 3, name)


def app_key(app):
    return app.get_id() or app.get_executable() or app.get_display_name()


def ranked_apps(apps, query, recent=()):
    normalized = normalize(query)
    positions = {key: i for i, key in enumerate(recent)}
    matches = {}
    for app in apps:
        key = app_key(app)
        score = rank(app, normalized)
        if score is not None and key not in matches:
            matches[key] = (score, app)
    return [app for _, app in sorted(matches.values(),
                    key=lambda item: (item[0][0], positions.get(app_key(item[1]), len(positions)), item[0][1]))]


def styled(widget, cls):
    widget.get_style_context().add_class(cls)
    return widget


class EnvLight(Window):
    def __init__(self, **kwargs):
        super().__init__(layer="top", anchor="center", title="envshell",
                         exclusivity="none", keyboard_mode="on-demand",
                         name="env-light", visible=False, all_visible=False, **kwargs)
        GtkLayerShell.set_namespace(self, "envshell-launcher")
        self.surface = styled(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12), "env-light-surface")
        self.surface.set_size_request(LAYOUTS["apps"][0], -1)
        self.window_switcher = EnvSpace()
        self._mode = "apps"
        self._picker_generation = 0
        self._picker_items = []
        self._picker_loading = False
        self._picker_error = ""
        self._thumb_token = 0
        self._thumbs = OrderedDict()
        self._thumb_targets = {}
        self._thumb_worker = LatestImages(self._decode_thumbnail, self._set_thumbnail, GLib.idle_add)
        self._idle_trim_source = 0
        self._shown = False
        self._recent_emojis = []
        self._emoji_cache = None
        self._wallpapers = pickers.WallpaperService()
        self._clip_items = []
        self._clip_generation = 0
        self._clip_busy = False
        self._confirm_clear = False
        self._clipboard = ClipboardHistory()
        GLib.timeout_add_seconds(1, self._check_clipboard_start)
        self._tabs = {}
        tab_bar = styled(Gtk.Box(spacing=4, homogeneous=True), "env-light-tabs")
        for mode, caption in MODE_TABS:
            button = styled(Gtk.Button(label=caption), "env-light-tab")
            button.set_can_focus(False)
            button.connect("clicked", self._tab_clicked, mode)
            self._tabs[mode] = button
            tab_bar.pack_start(button, True, True, 0)
        self.surface.pack_start(tab_bar, False, False, 0)
        self._clipboard_toolbar = styled(Gtk.Box(spacing=6), "env-light-toolbar")
        # The Historial tab already labels this mode.
        self._pause_button = styled(Gtk.Button(label="Pausar"), "env-light-tool")
        self._pause_button.connect("clicked", self._clip_pause)
        self._clear_button = styled(Gtk.Button(label="Borrar todo"), "env-light-tool")
        self._clear_button.connect("clicked", self._clip_clear)
        self._clipboard_toolbar.pack_end(self._clear_button, False, False, 0)
        self._clipboard_toolbar.pack_end(self._pause_button, False, False, 0)
        self._clipboard_toolbar.show_all()
        self._clipboard_toolbar.set_no_show_all(True)
        self._clipboard_toolbar.hide()
        # Packed into the shared footer below.
        self._picker_toolbar = styled(Gtk.Box(spacing=6), "env-light-toolbar")
        # The active tab indicates which picker is open.
        self._folder_button = styled(Gtk.Button(label="Carpeta"), "env-light-tool")
        self._folder_button.connect("clicked", self._open_wallpapers_folder)
        self._refresh_button = styled(Gtk.Button(label="Actualizar"), "env-light-tool")
        self._refresh_button.connect("clicked", lambda *_: self._picker_load(refresh=True))
        self._picker_toolbar.pack_end(self._refresh_button, False, False, 0)
        self._picker_toolbar.pack_end(self._folder_button, False, False, 0)
        self._picker_toolbar.show_all()
        self._picker_toolbar.set_no_show_all(True)
        self._picker_toolbar.hide()
        # Packed into the shared footer below.
        self.search_entry = styled(Gtk.SearchEntry(), "env-light-search")
        self.search_entry.set_placeholder_text("Buscar aplicaciones o calcular…")
        self.search_entry.connect("changed", self._search)
        self.search_entry.connect("key-press-event", self._key)
        self.search_entry.connect("activate", self._enter)
        self.surface.pack_start(self.search_entry, False, False, 0)
        self.results = styled(Gtk.ListBox(), "env-light-results")
        self.results.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.results.set_activate_on_single_click(True)
        self.results.connect("row-activated", self._activate)
        self.results.set_header_func(self._section_header)
        self.surface.reorder_child(self.search_entry, 0)
        self.list_scroll = self._make_scroll(self.results)
        self.grid = styled(Gtk.FlowBox(), "env-light-grid")
        self.grid.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.grid.set_activate_on_single_click(True)
        self.grid.set_homogeneous(True)
        self.grid.set_row_spacing(8)
        self.grid.set_column_spacing(8)
        self.grid.set_valign(Gtk.Align.START)
        self.grid.connect("child-activated", self._activate)
        self.grid_scroll = self._make_scroll(self.grid)
        # Only one results viewport participates in the layout at a time.
        for scroll in (self.list_scroll, self.grid_scroll):
            scroll.show_all()
            scroll.set_no_show_all(True)
            scroll.hide()
            scroll.set_min_content_height(VIEW_HEIGHT)
            scroll.set_max_content_height(VIEW_HEIGHT)
            scroll.set_size_request(-1, VIEW_HEIGHT)
            self.surface.pack_start(scroll, True, True, 0)
        self.scroll = self.list_scroll
        self.status = styled(Gtk.Label(label="", xalign=0), "env-light-status")
        self.status.set_ellipsize(Pango.EllipsizeMode.END)
        self.status.set_max_width_chars(78)
        footer = styled(Gtk.Box(spacing=8), "env-light-footer")
        footer.set_size_request(-1, 36)
        footer.pack_start(self.status, True, True, 0)
        footer.pack_end(self._clipboard_toolbar, False, False, 0)
        footer.pack_end(self._picker_toolbar, False, False, 0)
        self.surface.pack_start(footer, False, False, 0)
        self.children = self.surface
        self._apply_layout()
        self._all_apps = []
        self._recent = []
        self._last_query = None
        self._bus = None
        self._registration = 0
        self._node = Gio.DBusNodeInfo.new_for_xml(BUS_XML)
        self._owner = Gio.bus_own_name(Gio.BusType.SESSION, BUS_NAME, Gio.BusNameOwnerFlags.NONE,
                                       self._bus_acquired, None, None)
        self.connect("destroy", self._destroy)
        if self._wallpapers.current():
            threading.Thread(target=self._restore_wallpaper, daemon=True).start()

    def _make_scroll(self, child):
        scroll = styled(Gtk.ScrolledWindow(), "env-light-scroll")
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        # A maximum alone leaves GtkScrolledWindow's minimum at essentially zero.
        # Explicit height guarantees a useful viewport even before async data arrives.
        scroll.set_propagate_natural_height(False)
        scroll.add(child)
        return scroll

    def _apply_layout(self):
        width, height, columns = LAYOUTS[self._mode]
        self.surface.set_size_request(width, -1)
        for mode, button in self._tabs.items():
            context = button.get_style_context()
            if mode == self._mode:
                context.add_class("active")
            else:
                context.remove_class("active")
        grid_mode = self._mode in GRID_MODES
        self.scroll = self.grid_scroll if grid_mode else self.list_scroll
        self.list_scroll.set_visible(not grid_mode)
        self.grid_scroll.set_visible(grid_mode)
        # Both scrollers have the same fixed viewport size from construction.
        if grid_mode:
            self.grid.set_min_children_per_line(1)
            self.grid.set_max_children_per_line(columns)
            self.grid.set_min_children_per_line(columns)
            self.grid.set_column_spacing(10 if self._mode == "wallpapers" else 6)
            self.grid.set_row_spacing(10 if self._mode == "wallpapers" else 6)
        # Don't request a new window size on each tab change.
        self.surface.queue_resize()

    def _tab_clicked(self, _button, mode):
        if self._mode != mode:
            self.toggle_mode(mode)
        else:
            self.search_entry.grab_focus()

    def _clear_results(self):
        for view in (self.results, self.grid):
            for child in view.get_children():
                child.destroy()

    def _selection_view(self):
        return self.grid if self._mode in GRID_MODES else self.results

    def _selected(self):
        if self._mode in GRID_MODES:
            children = self.grid.get_selected_children()
            return children[0] if children else None
        return self.results.get_selected_row()

    def _select(self, child):
        if self._mode in GRID_MODES:
            self.grid.select_child(child)
        else:
            self.results.select_row(child)

    def _show_results(self):
        view = self._selection_view()
        view.show_all()
        children = view.get_children()
        if children:
            self._select(children[0])
        self.scroll.get_vadjustment().set_value(0)

    def _bus_acquired(self, connection, *_):
        self._bus = connection
        self._registration = connection.register_object(BUS_PATH, self._node.interfaces[0],
                                                          self._bus_call, None, None)

    def _bus_call(self, connection, sender, path, interface, method, params, invocation):
        if method == "Toggle" and hasattr(self, "_mousecapture_parent"):
            self.toggle_mode("apps")
            invocation.return_value(GLib.Variant("()", ()))
        else:
            invocation.return_dbus_error(BUS_NAME + ".Unavailable", "Launcher not ready")

    def _destroy(self, *_):
        self._shown = False
        self._cancel_idle_trim()
        self._thumb_worker.close()
        self._thumb_targets.clear()
        self._thumbs.clear()
        self._emoji_cache = None
        self._all_apps.clear()
        self.window_switcher.destroy()
        self._clipboard.close()
        if self._registration and self._bus:
            self._bus.unregister_object(self._registration)
        if self._owner:
            Gio.bus_unown_name(self._owner)

    def _init_mousecapture(self, mousecapture):
        self._mousecapture_parent = mousecapture
        self.add_keybinding("Escape", self._hide)

    def _hide(self, *_):
        if self._mousecapture_parent.is_visible():
            self._mousecapture_parent.toggle_mousecapture()

    def _focus_entry(self):
        if self.is_visible():
            self.search_entry.grab_focus()
            self.search_entry.set_position(-1)
        return False

    def _check_clipboard_start(self):
        if self._clipboard.running:
            logger.info("[Clipboard] Temporary history ready")
        else:
            logger.warning("[Clipboard] History unavailable or paused; check Super+V")
        return False

    def toggle_mode(self, mode):
        if mode not in ("apps", "clipboard", *EXTRA_MODES):
            raise ValueError("Modo inválido")
        capture = self._mousecapture_parent
        if mode == "windows":
            self._hide()
            self.window_switcher.toggle_manual()
            return
        self.window_switcher.cancel()
        if capture.is_visible():
            if self._mode == mode:
                capture.toggle_mousecapture()
            else:
                self._mode = mode
                self._set_mousecapture(True, switching=True)
        else:
            self._mode = mode
            capture.toggle_mousecapture()

    def _cancel_idle_trim(self):
        if self._idle_trim_source:
            GLib.source_remove(self._idle_trim_source)
            self._idle_trim_source = 0

    def _idle_trim(self):
        self._idle_trim_source = 0
        if not self._shown:
            self._thumbs.clear()
            self._emoji_cache = None
        return False

    def _reset_thumbnails(self):
        self._thumb_token += 1
        self._thumb_targets.clear()
        self._thumb_worker.update(self._thumb_token)

    def _set_mousecapture(self, visible, switching=False):
        self._shown = bool(visible)
        self._cancel_idle_trim()
        self.keyboard_mode = "exclusive" if visible else "none"
        self.pass_through = not visible
        self._clip_generation += 1
        self._picker_generation += 1
        self._reset_thumbnails()
        self._picker_loading = False
        self._picker_items = []
        self._picker_error = ""
        self._clip_busy = False
        self._clip_items = []
        self._confirm_clear = False
        self._clear_button.set_label("Borrar todo")
        self._last_query = None
        if visible:
            self._apply_layout()
            if self._mode in ("apps", "windows"):
                self._all_apps = [app for app in Gio.AppInfo.get_all() if app.should_show()]
            if self._mode == "clipboard":
                self._picker_toolbar.hide()
                self._clipboard_toolbar.show()
                self.search_entry.set_placeholder_text("Buscar en el portapapeles…")
                self.search_entry.set_text("")
                self._pause_button.set_label("Pausar" if self._clipboard.running else "Reanudar")
                self._clip_task(self._clipboard.list)
            elif self._mode in EXTRA_MODES:
                self._clipboard_toolbar.hide()
                _, placeholder = LABELS[self._mode]
                self._picker_toolbar.show()
                self._folder_button.set_visible(self._mode == "wallpapers")
                self._refresh_button.set_visible(self._mode != "emojis")
                self.search_entry.set_placeholder_text(placeholder)
                self.search_entry.set_text("")
                self._picker_load()
            else:
                self._picker_toolbar.hide()
                self._clipboard_toolbar.hide()
                self.search_entry.set_placeholder_text("Buscar aplicaciones o calcular…")
                if switching or c.get_rule("EnvLight.clear-search-on-toggle"):
                    self.search_entry.set_text("")
            self._last_query = None
            self._search()
            self.surface.show_all()
            self.set_visible(True)
            GLib.idle_add(self._focus_entry)
        else:
            if self._mode == "clipboard" or self._mode in EXTRA_MODES:
                # Drop previews, window titles and search terms when closed.
                self.search_entry.set_text("")
            self._clear_results()
            self._all_apps.clear()
            self._idle_trim_source = GLib.timeout_add_seconds(60, self._idle_trim)
            self._mode = "apps"
            self._picker_toolbar.hide()
            self._clipboard_toolbar.hide()
            self.set_visible(False)

    def _restore_wallpaper(self):
        try:
            self._wallpapers.restore()
        except Exception:
            logger.warning("[Wallpapers] No se pudo restaurar el fondo guardado")

    def _open_wallpapers_folder(self, *_):
        try:
            folder = pickers.pictures_dir() / "Wallpapers"
            folder.mkdir(parents=True, exist_ok=True)
            self._launch_external(["gio", "open", str(folder)])
        except (OSError, ValueError):
            self.status.set_text("No se pudo abrir la carpeta")

    def _picker_load(self, refresh=False):
        mode = self._mode
        if mode not in EXTRA_MODES or self._picker_loading:
            return
        if mode == "wallpapers" and refresh:
            self._thumbs.clear()
        if mode == "emojis" and self._emoji_cache is not None and not refresh:
            self._picker_items = self._emoji_cache
            self._last_query = None
            self._search()
            return
        self._picker_loading = True
        self._picker_error = ""
        generation = self._picker_generation
        self.status.set_text("Cargando…")
        worker_fn = {"windows": pickers.get_windows,
                     "wallpapers": pickers.scan_wallpapers,
                     "emojis": pickers.get_emojis}[mode]
        def worker():
            try:
                items, error = worker_fn(), ""
            except Exception as exc:
                items, error = [], str(exc) if isinstance(exc, RuntimeError) else "No se pudieron cargar los elementos"
            GLib.idle_add(self._picker_loaded, generation, mode, items, error)
        threading.Thread(target=worker,daemon=True).start()

    def _picker_loaded(self, generation, mode, items, error):
        if generation != self._picker_generation or self._mode != mode:
            return False
        self._picker_loading = False
        self._picker_error = error
        self._picker_items = items
        if mode == "emojis" and not error:
            self._emoji_cache = items
        self._last_query = None
        self._search()
        return False

    def _window_icon(self, client):
        target = client.app_class.casefold()
        for app in self._all_apps:
            desktop = (app.get_id() or "").casefold().removesuffix(".desktop")
            exe = Path(app.get_executable() or "").name.casefold()
            if target in (desktop,exe) or (target == "zen" and desktop in ("zen-browser","app.zen_browser.zen")):
                if app.get_icon():
                    return app.get_icon()
        return Gio.ThemedIcon.new("preferences-system-windows-symbolic")

    def _picker_render(self, query):
        self._reset_thumbnails()
        token = self._thumb_token
        pending_thumbs = []
        mode = self._mode
        count = 0
        if mode == "windows":
            entries = [client for client in self._picker_items
                       if pickers.matches(query,client.title,client.app_class,"escritorio "+client.workspace)][:80]
            for client in entries:
                info = client.app_class+" · Escritorio "+client.workspace
                row = self._row(client.title,info,self._window_icon(client),None,
                                action="Actual" if client.active else "Enfocar")
                row.window_address = client.address
            count = len(entries)
        elif mode == "emojis":
            entries = pickers.find_emojis(self._picker_items,query,self._recent_emojis)
            for e in entries:
                tile = styled(Gtk.FlowBoxChild(), "env-light-emoji-tile")
                glyph = styled(Gtk.Label(label=e.char), "env-light-emoji")
                glyph.set_size_request(49, 48)
                tile.set_tooltip_text(e.name + " · " + pickers.GROUP_ES.get(e.group,e.group))
                tile.emoji_char = e.char
                tile.add(glyph)
                self.grid.add(tile)
            count = len(entries)
        elif mode == "wallpapers":
            current = self._wallpapers.current()
            entries = pickers.find_wallpapers(self._picker_items,query,current)
            for path in entries:
                tile = styled(Gtk.FlowBoxChild(), "env-light-wallpaper-tile")
                box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
                preview_frame = styled(Gtk.Box(), "env-light-preview")
                preview = Gtk.Image.new_from_icon_name("image-x-generic-symbolic",Gtk.IconSize.DIALOG)
                preview.set_size_request(206,116)
                preview.set_pixel_size(32)
                preview_frame.pack_start(preview, True, True, 0)
                box.pack_start(preview_frame, False, False, 0)
                title = styled(Gtk.Label(label=path.stem, xalign=0), "env-light-title")
                title.set_ellipsize(Pango.EllipsizeMode.END)
                title.set_max_width_chars(23)
                box.pack_start(title, False, False, 0)
                subtitle = styled(Gtk.Label(label="En uso" if path == current else path.parent.name,
                                            xalign=0), "env-light-description")
                subtitle.set_ellipsize(Pango.EllipsizeMode.END)
                subtitle.set_max_width_chars(23)
                box.pack_start(subtitle, False, False, 0)
                if path == current:
                    tile.get_style_context().add_class("current")
                tile.set_tooltip_text(str(path))
                tile.wallpaper_path = path
                tile.add(box)
                self.grid.add(tile)
                key = str(path)
                cached = self._thumbs.get(key)
                if cached is not None:
                    preview.set_from_pixbuf(cached)
                    self._thumbs.move_to_end(key)
                else:
                    pending_thumbs.append((key,preview))
            count = len(entries)
            if pending_thumbs:
                self._load_thumbnails(token,pending_thumbs)
        if self._picker_loading:
            hint = "Cargando…"
        elif self._picker_error:
            hint = self._picker_error
        elif not count:
            hint = ("Añadí imágenes a Pictures/Wallpapers o pegá una ruta" if mode == "wallpapers" and not query
                    else "Sin resultados")
        else:
            hint = {"windows":"↑ ↓ Seleccionar · Enter Enfocar · Esc Cerrar",
                    "emojis":str(count)+" emojis · Enter Copiar · Ctrl+V Pegar",
                    "wallpapers":str(count)+" fondos · Enter Aplicar · F5 Actualizar"}[mode]
        self.status.set_text(hint)
        self._show_results()

    @staticmethod
    def _decode_thumbnail(path):
        return GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 206, 116, True)

    def _load_thumbnails(self, token, pending):
        self._thumb_targets = {path: image for path, image in pending}
        self._thumb_worker.update(token, self._thumb_targets)

    def _set_thumbnail(self, token, key, pixbuf):
        if token == self._thumb_token and self._shown and self._mode == "wallpapers":
            image = self._thumb_targets.pop(key, None)
            if pixbuf is not None and image is not None:
                self._thumbs[key] = pixbuf
                self._thumbs.move_to_end(key)
                trim_images(self._thumbs, 64, 6 * MIB)
                image.set_from_pixbuf(pixbuf)
        return False

    def _picker_activate(self, row):
        if self._mode == "windows" and hasattr(row,"window_address"):
            address = row.window_address
            self._hide()
            def worker():
                time.sleep(.10)
                try:
                    pickers.focus_window(address)
                except (RuntimeError,ValueError):
                    notify("Ventana no disponible","Es posible que ya se haya cerrado.")
            threading.Thread(target=worker,daemon=True).start()
        elif self._mode == "emojis" and hasattr(row,"emoji_char"):
            char = row.emoji_char
            self._copy(char)
            self._recent_emojis = [char]+[c for c in self._recent_emojis if c != char]
            self._recent_emojis = self._recent_emojis[:16]
            self._hide()
        elif self._mode == "wallpapers" and hasattr(row,"wallpaper_path"):
            if self._picker_loading:
                return
            self._picker_loading = True
            self.status.set_text("Aplicando fondo…")
            generation = self._picker_generation
            path = row.wallpaper_path
            def worker():
                try:
                    self._wallpapers.apply(path)
                    error = ""
                except Exception as exc:
                    error = str(exc) if isinstance(exc,RuntimeError) else "No se pudo aplicar el fondo"
                GLib.idle_add(self._wallpaper_done,generation,error)
            threading.Thread(target=worker,daemon=True).start()

    def _wallpaper_done(self, generation, error):
        if generation != self._picker_generation or self._mode != "wallpapers":
            return False
        self._picker_loading = False
        if error:
            self.status.set_text(error)
        else:
            self._hide()
        return False

    def _clip_task(self, operation, *, copy=False):
        if self._clip_busy:
            return
        self._clip_busy = True
        generation = self._clip_generation
        self.status.set_text("Cargando…")
        def worker():
            try:
                result, error = operation(), None
            except Exception:
                result, error = None, self._clipboard.error or "No se pudo completar la acción"
            GLib.idle_add(self._clip_finished, generation, copy, result, error)
        threading.Thread(target=worker, daemon=True).start()

    def _clip_finished(self, generation, copy, result, error):
        if generation != self._clip_generation or self._mode != "clipboard":
            return False
        self._clip_busy = False
        self._pause_button.set_label("Pausar" if self._clipboard.running else "Reanudar")
        if error:
            self.status.set_text(error)
        elif copy:
            self._hide()
        else:
            self._clip_items = result
            self._last_query = None
            self._search()
        return False

    def _clip_pause(self, *_):
        if self._clip_busy:
            return
        def change():
            if self._clipboard.running:
                self._clipboard.pause()
            else:
                self._clipboard.start()
            return self._clipboard.list()
        self._clip_task(change)

    def _clip_clear(self, *_):
        if self._clip_busy:
            return
        if not self._confirm_clear:
            self._confirm_clear = True
            self._clear_button.set_label("Confirmar borrado")
            return
        self._confirm_clear = False
        self._clear_button.set_label("Borrar todo")
        self._clip_task(self._clipboard.clear)

    def _clip_render(self, query):
        words = normalize(query).split()
        entries = [item for item in self._clip_items
                   if all(w in normalize(item.preview + (" imagen" if item.image else "")) for w in words)]
        for item in entries:
            title = "Imagen" if item.image else (item.preview or "Texto")
            caption = item.preview if item.image else "Texto"
            icon = "image-x-generic-symbolic" if item.image else "edit-copy-symbolic"
            row = self._row(title, caption, Gio.ThemedIcon.new(icon), None, action="Copiar")
            row.clipboard_id = item.id
        if self._clip_busy:
            hint = "Cargando…"
        elif not entries:
            hint = self._clipboard.error or ("Sin coincidencias" if query else "Todavía no hay elementos")
        else:
            hint = "↑ ↓ Seleccionar  ·  Enter Copiar  ·  Ctrl+Supr Borrar"
        if not self._clipboard.running and not self._clip_busy:
            hint = "Pausado · " + hint
        self.status.set_text(hint)
        self._show_results()

    def _key(self, _, event):
        if event.keyval == Gdk.KEY_Escape:
            self._hide()
            return True
        if self._mode in EXTRA_MODES and event.keyval == Gdk.KEY_F5:
            self._picker_load(refresh=True)
            return True
        if self._mode == "clipboard":
            if event.keyval == Gdk.KEY_F5:
                self._clip_task(self._clipboard.list)
                return True
            if event.keyval == Gdk.KEY_Delete and event.state & Gdk.ModifierType.CONTROL_MASK:
                row = self.results.get_selected_row()
                if row and hasattr(row, "clipboard_id"):
                    self._clip_task(lambda key=row.clipboard_id: self._clipboard.delete(key))
                return True
        if event.keyval in (Gdk.KEY_l, Gdk.KEY_L) and event.state & Gdk.ModifierType.CONTROL_MASK:
            self.search_entry.select_region(0, -1)
            return True
        columns = LAYOUTS[self._mode][2]
        steps = {Gdk.KEY_Down: columns, Gdk.KEY_Up: -columns,
                 Gdk.KEY_Page_Down: columns*4, Gdk.KEY_Page_Up: -columns*4}
        if self._mode in GRID_MODES and (not self.search_entry.get_text() or
                event.state & Gdk.ModifierType.MOD1_MASK):
            steps.update({Gdk.KEY_Left: -1, Gdk.KEY_Right: 1})
        if event.keyval not in steps:
            return False
        self._search()
        children = self._selection_view().get_children()
        if not children:
            return True
        current = self._selected()
        index = current.get_index() if current else -1
        child = children[max(0, min(len(children)-1, index+steps[event.keyval]))]
        self._select(child)
        adjustment = self.scroll.get_vadjustment()
        allocation = child.get_allocation()
        if allocation.y < adjustment.get_value():
            adjustment.set_value(allocation.y)
        elif allocation.y + allocation.height > adjustment.get_value()+adjustment.get_page_size():
            adjustment.set_value(allocation.y + allocation.height-adjustment.get_page_size())
        return True

    def _enter(self, *_):
        self._search()
        row = self._selected()
        if row:
            self._activate(self._selection_view(), row)

    def _activate(self, _, row):
        if self._mode in EXTRA_MODES:
            self._picker_activate(row)
            return
        if self._mode == "clipboard":
            if hasattr(row, "clipboard_id"):
                self._clip_task(lambda key=row.clipboard_id: self._clipboard.restore(key), copy=True)
            return
        try:
            row.run_action()
        except (GLib.Error, OSError, ValueError) as exc:
            self.status.set_text("No se pudo completar la acción")
            logger.warning(f"[EnvLight] Launch failed: {type(exc).__name__}")
            return
        self._hide()

    def _copy(self, result):
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(result, -1)

    def _launch_external(self, args):
        spawn_scoped(args)

    def _launch(self, app):
        launch_desktop(app)
        key = app_key(app)
        self._recent = [key] + [k for k in self._recent if k != key]
        self._recent = self._recent[:8]

    def _web(self, url):
        self._launch_external(["gio","open",url])

    def _section_header(self, row, before, *_):
        section = getattr(row, "section", "")
        if section and (before is None or section != getattr(before, "section", "")):
            header = styled(Gtk.Label(label=section, xalign=0), "env-light-section")
            row.set_header(header)
            header.show()
        else:
            row.set_header(None)

    def _row(self, title, description, gicon, run, section="", action="Abrir", image_widget=None):
        row = styled(Gtk.ListBoxRow(), "env-light-row")
        row.run_action = run
        row.section = section
        box = Gtk.Box(spacing=13)
        box.set_size_request(-1, 42)
        image = image_widget
        if image is None:
            image = Gtk.Image.new_from_gicon(gicon, Gtk.IconSize.DIALOG)
            image.set_pixel_size(36)
        box.pack_start(image, False, False, 0)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        for value, cls in ((title, "env-light-title"), (description, "env-light-description")):
            if not value:
                continue
            label = styled(Gtk.Label(label=value, xalign=0), cls)
            label.set_ellipsize(Pango.EllipsizeMode.END)
            label.set_max_width_chars(44)
            col.pack_start(label, False, False, 0)
        box.pack_start(col, True, True, 0)
        indicator = styled(Gtk.Label(label=action), "env-light-row-action")
        indicator.set_valign(Gtk.Align.CENTER)
        box.pack_end(indicator, False, False, 0)
        row.add(box)
        self.results.add(row)
        return row

    def _search(self, *_):
        if not self._shown:
            return
        query = self.search_entry.get_text().strip()
        if query == self._last_query:
            return
        self._last_query = query
        self._clear_results()
        if self._mode == "clipboard":
            self._clip_render(query)
            return
        if self._mode in EXTRA_MODES:
            self._picker_render(query)
            return
        hint = "↑ ↓ Seleccionar     ·     Enter Abrir     ·     Esc Cerrar"
        if query.startswith("="):
            try:
                result = calculate(query[1:].strip())
                self._row(result, "Copiar resultado", Gio.ThemedIcon.new("accessories-calculator"),
                          lambda: self._copy(result), section="Calculadora", action="Copiar")
            except (ValueError, SyntaxError, ArithmeticError, RecursionError):
                hint = "Expresión inválida · Ejemplo: = (8 + 2) * 3"
        elif query.startswith(("ddg ", "wi ")):
            prefix, terms = query.split(" ", 1)
            url = ("https://duckduckgo.com/?q=" if prefix == "ddg"
                   else "https://es.wikipedia.org/w/index.php?search=") + quote(terms, safe="")
            self._row("Buscar en " + ("DuckDuckGo" if prefix == "ddg" else "Wikipedia"), terms,
                      Gio.ThemedIcon.new("web-browser"), lambda: self._web(url), action="Buscar")
        else:
            matches = ranked_apps(self._all_apps, query, self._recent)
            if query:
                for app in matches[:50]:
                    self._app_row(app)
                if not matches:
                    hint = "Sin aplicaciones coincidentes"
                    url = "https://duckduckgo.com/?q=" + quote(query, safe="")
                    self._row("Buscar en DuckDuckGo", query, Gio.ThemedIcon.new("web-browser"),
                              lambda: self._web(url), action="Buscar")
            else:
                recent = set(self._recent)
                for app in matches:
                    if app_key(app) in recent:
                        self._app_row(app, "Recientes")
                for app in [a for a in matches if app_key(a) not in recent][:30]:
                    self._app_row(app, "Aplicaciones")
                if not matches:
                    hint = "No hay aplicaciones disponibles"
        self.status.set_text(hint)
        self._show_results()


    def _app_row(self, app, section=""):
        self._row(app.get_display_name(), app.get_description() or app.get_executable(),
                  app.get_icon() or Gio.ThemedIcon.new("application-x-executable"),
                  lambda a=app: self._launch(a), section=section)
