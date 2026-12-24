"""Calendar and StatusNotifierItem tray for the envShell glass panel."""
from datetime import date
from pathlib import Path
import threading
import gi
from gi.repository import Gio, GLib, Gtk, Gdk, GdkPixbuf
from loguru import logger

WATCHER = "org.kde.StatusNotifierWatcher"
ITEM = "org.kde.StatusNotifierItem"
PROPERTIES = "org.freedesktop.DBus.Properties"
MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
          "agosto", "septiembre", "octubre", "noviembre", "diciembre")
DAYS = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")


def styled(widget, name):
    widget.get_style_context().add_class(name)
    return widget


def label(text, name, limit=None):
    lab = styled(Gtk.Label(label=text, xalign=0), name)
    if limit:
        from gi.repository import Pango
        lab.set_ellipsize(Pango.EllipsizeMode.END)
        lab.set_max_width_chars(limit)
        lab.set_single_line_mode(True)
    return lab


class CalendarView(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.heading = label("", "cc-calendar-heading")
        self.pack_start(self.heading, False, False, 0)
        self.calendar = styled(Gtk.Calendar(), "cc-calendar")
        self.calendar.set_display_options(Gtk.CalendarDisplayOptions.SHOW_HEADING |
                                          Gtk.CalendarDisplayOptions.SHOW_DAY_NAMES)
        self.calendar.connect("month-changed", self.highlight_today)
        self.pack_start(self.calendar, False, False, 0)
        today_button = styled(Gtk.Button(label="Hoy"), "cc-text-button")
        today_button.connect("clicked", self.reset)
        self.pack_start(today_button, False, False, 0)
        self.reset()

    def reset(self, *_):
        today = date.today()
        self.heading.set_text(f"{DAYS[today.weekday()]} {today.day} de {MONTHS[today.month-1]}")
        self.calendar.select_month(today.month-1, today.year)
        self.calendar.select_day(today.day)
        self.highlight_today()

    def highlight_today(self, *_):
        today = date.today()
        year, month, _ = self.calendar.get_date()
        self.calendar.clear_marks()
        if (year, month+1) == (today.year, today.month):
            self.calendar.mark_day(today.day)


def split_identifier(value):
    bus, slash, path = value.partition("/")
    if not Gio.dbus_is_name(bus):
        raise ValueError("Invalid SNI bus name")
    path = "/" + path if slash else "/StatusNotifierItem"
    if not GLib.Variant.is_object_path(path):
        raise ValueError("Invalid SNI object path")
    return bus, path


def read(bus, destination, path, iface, method, args=None, signature=None):
    result = bus.call_sync(destination, path, iface, method, args,
                           GLib.VariantType.new(signature) if signature else None,
                           Gio.DBusCallFlags.NO_AUTO_START, 900, None)
    return result.unpack()


def fetch_items(bus):
    registered = read(bus, WATCHER, "/StatusNotifierWatcher", PROPERTIES, "Get",
                      GLib.Variant("(ss)", (WATCHER, "RegisteredStatusNotifierItems")), "(v)")[0]
    results = []
    for identifier in dict.fromkeys(registered[:40]):
        try:
            dest, path = split_identifier(identifier)
            props = read(bus, dest, path, PROPERTIES, "GetAll", GLib.Variant("(s)", (ITEM,)), "(a{sv})")[0]
            title = props.get("Title") or props.get("Id") or dest
            icon = props.get("AttentionIconName") if props.get("Status") == "NeedsAttention" else None
            pixels = props.get("AttentionIconPixmap") if props.get("Status") == "NeedsAttention" else None
            pixels = pixels or props.get("IconPixmap") or []
            # Convert only a bounded, reasonable image. SNI pixels are big-endian ARGB.
            pixmap = None
            for width, height, data in sorted(pixels, key=lambda pix: abs(pix[0]-24)):
                if 0 < width <= 256 and 0 < height <= 256 and len(data) == width*height*4:
                    argb = bytes(data)
                    rgba = bytearray(len(argb))
                    rgba[0::4], rgba[1::4], rgba[2::4], rgba[3::4] = argb[1::4], argb[2::4], argb[3::4], argb[0::4]
                    pixmap = width, height, bytes(rgba)
                    break
            results.append((dest, path, str(title), str(icon or props.get("IconName") or ""),
                            pixmap, str(props.get("Menu") or ""), bool(props.get("ItemIsMenu")),
                            str(props.get("IconThemePath") or "")))
        except (GLib.Error, ValueError, TypeError, OverflowError):
            continue
    return results


def decode_menu(layout, depth=0, budget=None):
    """Interpret bounded DBusMenu layouts, including nested variants."""
    if budget is None:
        budget = [250]
    if hasattr(layout, "unpack"):
        layout = layout.unpack()
    if not isinstance(layout, (tuple, list)) or len(layout) != 3 or depth > 5 or budget[0] <= 0:
        return None
    ident, props, children = layout
    if type(ident) is not int or not -(2**31) <= ident < 2**31 or not isinstance(props, dict):
        return None
    budget[0] -= 1
    props = {k: v.unpack() if hasattr(v, "unpack") else v for k, v in props.items()}
    nodes = []
    if isinstance(children, (tuple, list)):
        for child in children[:250]:
            if budget[0] <= 0:
                break
            node = decode_menu(child, depth+1, budget)
            if node is not None:
                nodes.append(node)
    return ident, props, nodes


def load_dbusmenu(bus, destination, path, parent=0):
    iface = "com.canonical.dbusmenu"
    try:
        read(bus, destination, path, iface, "AboutToShow", GLib.Variant("(i)", (parent,)), "(b)")
    except GLib.Error:
        # Some implementations omit AboutToShow but still expose a layout.
        pass
    _, layout = read(bus, destination, path, iface, "GetLayout",
                     GLib.Variant("(iias)", (parent, 4, ["label", "type", "enabled", "visible",
                                                         "toggle-type", "toggle-state", "children-display"])),
                     "(u(ia{sv}av))")
    root = decode_menu(layout)
    return root[2] if root is not None else []


class TrayView(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.pack_start(label("Bandeja del sistema", "cc-calendar-heading"), False, False, 0)
        self.status = label("Consultando aplicaciones…", "cc-muted")
        self.status.set_line_wrap(True)
        self.pack_start(self.status, False, False, 0)
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_propagate_natural_height(True)
        scroll.set_min_content_height(0)
        scroll.set_max_content_height(250)
        scroll.add(self.rows)
        self.pack_start(scroll, True, True, 0)
        self._scroll = scroll
        self._snapshot = None
        self._active = False
        self._busy = False
        self._tick = 0
        self._watcher = None
        self._bus = None
        self._watch_id = 0
        self._strip = None
        self._strip_limit = 6
        self._page_active = False
        self._destroyed = False
        self._menu = None
        self._menu_pending = False
        self._menu_generation = 0
        try:
            self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            # Observe the existing watcher instead of taking its name. If it
            # vanishes (e.g. when Noctalia is removed), create Fabric's watcher.
            self._watch_id = Gio.bus_watch_name_on_connection(
                self._bus, WATCHER, Gio.BusNameWatcherFlags.NONE,
                self._owner_appeared, self._owner_vanished)
        except Exception as exc:
            logger.warning(f"[Panel tray] {exc}")
        self.connect("destroy", lambda *_: self._shutdown())

    def _owner_appeared(self, *_):
        if not self._destroyed:
            self._snapshot = None
            self._refresh()

    def _owner_vanished(self, *_):
        if self._destroyed or self._watcher is not None:
            return
        try:
            # Ensure a replacement did not claim the name before this callback.
            owned = read(self._bus, "org.freedesktop.DBus", "/org/freedesktop/DBus",
                         "org.freedesktop.DBus", "NameHasOwner", GLib.Variant("(s)", (WATCHER,)), "(b)")[0]
            if not owned:
                from fabric.system_tray.service import SystemTray
                self._watcher = SystemTray()
        except Exception as exc:
            logger.warning(f"[Panel tray] No se pudo iniciar watcher: {exc}")

    def make_strip(self, limit=6):
        if self._strip is None:
            self._strip_limit = max(1, min(40, int(limit)))
            self._strip = styled(Gtk.Box(spacing=3), "env-tray-strip")
            self._strip.set_name("system-tray")
            self._strip.set_valign(Gtk.Align.CENTER)
            self._strip.set_no_show_all(True)
            self._strip.connect("destroy", self._strip_destroyed)
            self._ensure_refresh()
            self._render_strip(self._snapshot or [])
        return self._strip

    def _strip_destroyed(self, *_):
        self._strip = None
        if not self._page_active:
            self._stop_refresh()

    def start(self):
        self._page_active = True
        self._ensure_refresh()

    def stop(self):
        self._page_active = False
        if self._strip is None:
            self._stop_refresh()

    def _ensure_refresh(self):
        if self._active or self._destroyed:
            return
        self._active = True
        self._refresh()
        self._tick = GLib.timeout_add_seconds(3, self._refresh)

    def _stop_refresh(self):
        self._active = False
        if self._tick:
            GLib.source_remove(self._tick)
            self._tick = 0

    def _shutdown(self):
        self._destroyed = True
        self._menu_generation += 1
        if self._menu is not None:
            previous, self._menu = self._menu, None
            previous.destroy()
        self._stop_refresh()
        if self._watch_id:
            Gio.bus_unwatch_name(self._watch_id)
            self._watch_id = 0

    def _render_strip(self, items):
        if self._strip is None:
            return
        for child in self._strip.get_children():
            self._strip.remove(child)
        for item in items[:self._strip_limit]:
            self._strip.pack_start(self._row(item, compact=True), False, False, 0)
        if items:
            # no_show_all protects the strip from unrelated show_all calls.
            for child in self._strip.get_children():
                child.show_all()
            self._strip.show()
        else:
            self._strip.hide()

    def _refresh(self):
        if self._active and not self._busy:
            self._busy = True
            threading.Thread(target=self._worker, daemon=True).start()
        return self._active

    def _worker(self):
        try:
            items = fetch_items(self._bus) if self._bus else None
        except Exception as exc:
            logger.debug(f"[Panel tray] {exc}")
            items = None
        GLib.idle_add(self._apply, items)

    def _apply(self, items):
        self._busy = False
        if not self._active or self._menu_pending or self._menu is not None:
            return False
        if items == self._snapshot and items is not None:
            return False
        self._snapshot = items
        self._render_strip(items or [])
        for row in self.rows.get_children():
            self.rows.remove(row)
        if items is None:
            self.status.set_text("La bandeja no está disponible. Revisá el servicio de la sesión.")
        elif not items:
            self.status.set_text("No hay aplicaciones registradas en la bandeja.")
        else:
            self.status.set_text(f"{len(items)} aplicación" if len(items) == 1 else f"{len(items)} aplicaciones")
            for item in items:
                self.rows.pack_start(self._row(item), False, False, 0)
        self.rows.show_all()
        return False

    def _image(self, item, size):
        _, _, _, icon, pixmap, _, _, theme_path = item
        image = Gtk.Image.new_from_icon_name(icon or "application-x-executable", Gtk.IconSize.BUTTON)
        image.set_pixel_size(size)
        if pixmap:
            try:
                w, h, data = pixmap
                pix = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(data), GdkPixbuf.Colorspace.RGB, True, 8, w, h, w*4)
                ratio = size / max(w, h)
                image.set_from_pixbuf(pix.scale_simple(max(1, round(w*ratio)), max(1, round(h*ratio)), GdkPixbuf.InterpType.BILINEAR))
                return image
            except Exception:
                pass
        # SNI can supply a private icon theme path (common for Electron apps).
        try:
            theme = Gtk.IconTheme.get_default()
            if icon and theme and theme.has_icon(icon):
                return image
            if icon and theme_path and Path(theme_path).is_absolute():
                private = Gtk.IconTheme.new()
                private.set_search_path([theme_path])
                private.set_custom_theme("hicolor")
                info = private.lookup_icon(icon, size, Gtk.IconLookupFlags.FORCE_SIZE)
                if info:
                    image.set_from_pixbuf(info.load_icon())
                    return image
        except (GLib.Error, OSError, ValueError, TypeError):
            pass
        # A missing icon should not make the corresponding app inaccessible.
        image.set_from_icon_name("application-x-executable", Gtk.IconSize.BUTTON)
        image.set_pixel_size(size)
        return image

    def _row(self, item, compact=False):
        bus, path, title, icon, pixmap, menu, menu_only, theme_path = item
        button = styled(Gtk.Button(), "env-tray-icon" if compact else "cc-tray-row")
        image = self._image(item, 18 if compact else 22)
        if compact:
            button.add(image)
            button.set_size_request(24, 24)
        else:
            box = Gtk.Box(spacing=10)
            box.pack_start(image, False, False, 0)
            box.pack_start(label(title, "cc-title", 26), True, True, 0)
            button.add(box)
        button.set_tooltip_text(title)
        button.connect("button-press-event", self._event, item)
        button.connect("clicked", lambda *_: self._activate(item, None, "ContextMenu" if self._menu_first(item) else "Activate", button))
        return button

    def _menu_first(self, item):
        # Steam's AppIndicator can acknowledge Activate without opening anything.
        # Other SNI applications retain normal primary activation.
        identifier = " ".join(str(item[i]) for i in (0, 1, 2, 3)).lower()
        return self._has_menu(item) and (item[6] or "steam" in identifier)

    def _has_menu(self, item):
        return item[5].startswith("/") and item[5] != "/"

    def _event(self, button, event, item):
        if event.button in (1, 2, 3):
            action = "ContextMenu" if event.button == 3 or (event.button == 1 and self._menu_first(item)) else "SecondaryActivate" if event.button == 2 else "Activate"
            self._activate(item, event, action, button)
            return True
        return False

    def _activate(self, item, event, action, button=None, coords=None, try_menu=True):
        dest, path, _, _, _, menu, _, _ = item
        if not self._bus or self._destroyed:
            return
        if button is not None and not button.get_mapped():
            button = None
        if coords is None:
            coords = (int(event.x_root), int(event.y_root)) if event is not None else (0, 0)
        if action == "ContextMenu" and try_menu and button is not None and self._has_menu(item):
            self._open_remote_menu(item, button, event, coords)
            return
        saved_event = event.copy() if event is not None else None
        self._bus.call(dest, path, ITEM, action, GLib.Variant("(ii)", coords), None,
                       Gio.DBusCallFlags.NO_AUTO_START, 1500, None,
                       lambda conn, result, *_: self._finish_action(
                           conn, result, item, saved_event, action, button, coords))

    def _finish_action(self, bus, result, item, event, action, button, coords):
        try:
            bus.call_finish(result)
        except GLib.Error as exc:
            if self._destroyed:
                return
            remote = Gio.DBusError.get_remote_error(exc)
            optional = remote in ("org.freedesktop.DBus.Error.UnknownMethod",
                                  "org.freedesktop.DBus.Error.NotSupported")
            if action == "Activate" and optional:
                self._activate(item, event, "ContextMenu", button, coords)
            elif optional:
                logger.debug("[Panel tray] {} no implementa {}", item[2], action)
            else:
                logger.warning("[Panel tray] Acción no disponible: {}", exc)

    def _open_remote_menu(self, item, button, event, coords):
        # Fetch the real menu before showing a GTK popup. An empty asynchronous
        # libdbusmenu menu can disappear immediately on Wayland layer surfaces.
        self._menu_generation += 1
        token = self._menu_generation
        if self._menu is not None:
            previous, self._menu = self._menu, None
            previous.popdown()
            previous.destroy()
        self._menu_pending = True
        saved = event.copy() if event is not None else None
        def worker():
            try:
                menu = load_dbusmenu(self._bus, item[0], item[5])
                error = None
            except Exception as exc:
                menu, error = [], str(exc)
            GLib.idle_add(self._show_remote_menu, token, item, button, saved, coords, menu, error)
        threading.Thread(target=worker, daemon=True).start()

    def _show_remote_menu(self, token, item, button, event, coords, nodes, error):
        if self._destroyed or token != self._menu_generation:
            return False
        self._menu_pending = False
        if not button.get_mapped():
            self._refresh()
            return False
        if error or not nodes:
            logger.debug("[Panel tray] Menú DBusMenu no disponible para {}: {}", item[2], error or "vacío")
            self._activate(item, event, "ContextMenu", button, coords, try_menu=False)
            return False
        popup = Gtk.Menu()
        count = self._populate_menu(popup, nodes, item)
        if count == 0:
            popup.destroy()
            self._activate(item, event, "ContextMenu", button, coords, try_menu=False)
            return False
        self._menu = popup
        popup.get_style_context().add_class("env-dock-context")
        popup.connect("deactivate", self._remote_menu_closed)
        popup.attach_to_widget(button, None)
        popup.show_all()
        try:
            popup.popup_at_widget(button, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, event)
        except Exception as exc:
            logger.debug("[Panel tray] No se pudo mostrar el menú: {}", exc)
            self._menu = None
            popup.destroy()
            self._activate(item, event, "ContextMenu", button, coords, try_menu=False)
        return False

    def _remote_menu_closed(self, popup):
        if self._menu is popup:
            self._menu = None
            GLib.idle_add(popup.destroy)
            self._refresh()

    def _populate_menu(self, popup, nodes, item):
        count = 0
        for ident, props, children in nodes:
            if not props.get("visible", True):
                continue
            if props.get("type") == "separator":
                row = Gtk.SeparatorMenuItem()
            else:
                title = str(props.get("label") or "")[:300]
                if not title:
                    continue
                if props.get("toggle-type") in ("checkmark", "radio"):
                    row = Gtk.CheckMenuItem.new_with_mnemonic(title)
                    row.set_draw_as_radio(props.get("toggle-type") == "radio")
                    row.set_active(props.get("toggle-state") == 1)
                else:
                    row = Gtk.MenuItem.new_with_mnemonic(title)
                row.set_sensitive(bool(props.get("enabled", True)))
                if children or props.get("children-display") == "submenu":
                    sub = Gtk.Menu()
                    if not self._populate_menu(sub, children, item):
                        loading = Gtk.MenuItem.new_with_label("Cargando…")
                        loading.set_sensitive(False)
                        sub.append(loading)
                    row.set_submenu(sub)
                    # Refresh lazy submenus when they are opened.
                    sub.connect("map", self._refresh_submenu, item, ident)
                else:
                    row.connect("activate", self._menu_clicked, item, ident)
            popup.append(row)
            count += 1
        return count

    def _refresh_submenu(self, submenu, item, ident):
        token = self._menu_generation
        def worker():
            try:
                nodes = load_dbusmenu(self._bus, item[0], item[5], ident)
            except Exception:
                return
            GLib.idle_add(apply, nodes)
        def apply(nodes):
            if self._destroyed or token != self._menu_generation or self._menu is None:
                return False
            if not submenu.get_mapped():
                return False
            for child in submenu.get_children():
                submenu.remove(child)
            if not self._populate_menu(submenu, nodes, item):
                empty = Gtk.MenuItem.new_with_label("Sin opciones")
                empty.set_sensitive(False)
                submenu.append(empty)
            for child in submenu.get_children():
                child.show()
            return False
        threading.Thread(target=worker, daemon=True).start()

    def _menu_clicked(self, row, item, ident):
        # Events are sent to the owner's advertised menu, never executed as shell commands.
        if self._destroyed or not self._bus:
            return
        args = GLib.Variant("(isvu)", (ident, "clicked", GLib.Variant("i", 0),
                                       int(Gtk.get_current_event_time()) & 0xffffffff))
        def finished(bus, result, *_):
            try:
                bus.call_finish(result)
            except GLib.Error as exc:
                logger.warning("[Panel tray] No se pudo activar el menú de {}: {}", item[2], exc)
        self._bus.call(item[0], item[5], "com.canonical.dbusmenu", "Event", args, None,
                       Gio.DBusCallFlags.NO_AUTO_START, 1500, None, finished)
