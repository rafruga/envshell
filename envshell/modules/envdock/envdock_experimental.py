# Modified for the independent Rafruwu EnvShell adaptation (2026). See repository NOTICE and CREDITS.md; original notices retained.
import threading
import time
import sys
import os

from datetime import datetime

from fabric import Application, Fabricator
from fabric.widgets.button import Button
from fabric.widgets.svg import Svg
from fabric.widgets.image import Image
from fabric.widgets.label import Label
from fabric.widgets.box import Box
from fabric.widgets.eventbox import EventBox
from fabric.widgets.centerbox import CenterBox
from fabric.utils.helpers import exec_shell_command_async, get_relative_path
from fabric.hyprland.widgets import get_hyprland_connection
from fabric.widgets.wayland import WaylandWindow as Window
from gi.repository import GLib, Gtk, Gdk # type: ignore
import math
import re
from modules.envdock.dock_v3_support import DesktopCatalog, DockPins
from gi.repository import GdkPixbuf
from modules.envdock.dock_v4_support import (DockOrder, ordered, move_relative,
    select_monitor, dock_rect, visibility_geometry, motion_values)
# Rafruwu dock v4
# Rafruwu dock polish v3
import json
import ast

from loguru import logger

from gi.repository.GLib import idle_add # type: ignore


from config.c import c, app_list

from utils.functions import app_name_class
from utils.icon_resolver import IconResolver
from utils.graphics_runtime import FrameGate
from utils import dock_utilities
from utils.envgame_bus import GameClient, game_state
from utils.hypr_actions import window as hypr_window, launch as hypr_launch

global envshell_service
from utils.roam import envshell_service


# Rafruwu dock glass v2
class DockZoomIcon(Gtk.DrawingArea):
    """Draw high-resolution artwork without decoding it on every frame."""
    def __init__(self, key, pixbuf, base, peak, initial):
        super().__init__()
        self.set_has_window(False)
        self.set_name("dock-app-icon")
        self.key = key
        self.pixbuf = pixbuf
        self._art_surface = None
        self._surface_attempted = False
        self.base = float(base)
        self.peak = float(peak)
        self.extent = max(self.base, min(self.peak, float(initial)))
        self._requested = round(self.extent)
        self._opacity, self._bounce, self._pulse = 1.0, 0.0, 1.0
        self.set_size_request(self._requested, peak)
        self.connect("draw", self._draw_icon)
        self.show()

    def set_extent(self, value):
        value = max(self.base, min(self.peak, value))
        if abs(self.extent - value) < 0.001:
            return
        self.extent = value
        width = round(value)
        if width != self._requested:
            self._requested = width
            self.set_size_request(width, int(self.peak))
        self.queue_draw()

    def set_motion(self, opacity, bounce, pulse):
        state = (opacity, bounce, pulse)
        if state != (self._opacity, self._bounce, self._pulse):
            self._opacity, self._bounce, self._pulse = state
            self.queue_draw()

    def _draw_icon(self, widget, cr):
        if self.pixbuf is None:
            return False
        alloc = self.get_allocation()
        width = self.pixbuf.get_width()
        height = self.pixbuf.get_height()
        # Keep the artwork crisp, proportional and aligned to its bottom.
        scale = min(self.extent / max(width, height),
                    alloc.width / width, alloc.height / height)
        if scale <= 0:
            return False
        scale *= self._pulse
        x = (alloc.width - width * scale) / 2.0
        y = max(0.0, alloc.height - height * scale - self._bounce)
        cr.save()
        cr.translate(x, y)
        cr.scale(scale, scale)
        if not self._surface_attempted:
            self._surface_attempted = True
            try:
                self._art_surface = Gdk.cairo_surface_create_from_pixbuf(self.pixbuf, 1, None)
            except (AttributeError, TypeError, ValueError, RuntimeError):
                pass
        if self._art_surface is not None:
            cr.set_source_surface(self._art_surface, 0, 0)
        else:
            Gdk.cairo_set_source_pixbuf(cr, self.pixbuf, 0, 0)
        cr.paint_with_alpha(self._opacity)
        cr.restore()
        return False


# Rafruwu dock stage 1
class EnvDock(Window):
	"""Hackable dock for envshell."""
	def __init__(self, **kwargs):
		super().__init__(
			layer="top",
			title="envshell-dock",
			anchor=self.get_pos(),
			exclusivity="auto" if c.get_rule("Dock.exclusive") else "none",
			name="env-dock",
			h_expand=True,
			v_expand=True,
			size=(round(c.get_rule("Dock.size") * 59), round(c.get_rule("Dock.size") * 59)),
			margin=self.visible_margin(),
			**kwargs,
		)

		self.is_hidden = False
		self._has_windows = False
		self._fullscreen = False
		self._fullscreen_hidden = False
		self._last_margin = self.visible_margin()
		self._last_apps = None
		self._last_signature = None
		self._refresh_pending = 0
		self._last_geometry_check = 0.0
		self.last_hovered = datetime.now()

		self._catalog = DesktopCatalog()
		self._pins = DockPins()
		self._utility_kinds = dock_utilities.configured()
		self._order = DockOrder()
		try:
			self._pinned_order = self._order.load()
		except (OSError, ValueError) as e:
			logger.warning(f"[Dock] Orden local no legible: {e}")
			self._pinned_order = []
		self._running_order = []
		self._dragging = None
		self._drag_guard = 0.0
		self._drag_pending = False
		self._overlap = False
		self._appeared = {}
		self._launched = {}
		self._rendered_keys = None
		self._indicator_anim = {}
		self._item_widgets = {}
		self._exit_pending = None
		self._context_menu = None
		self._menu_pending = None
		self._zoom_areas = []
		self._zoom_memory = {}
		self._zoom_cache = {}
		self._zoom_tick_id = None
		self._zoom_time = None
		self._frame_gate = FrameGate()

		if self.get_orientation() == "horizontal": idle_add(lambda: self.set_property("height-request", round(c.get_rule("Dock.size") * 59)))
		else: idle_add(lambda: self.set_property("width-request", round(c.get_rule("Dock.size") * 59)))
		idle_add(lambda: self.set_property("anchor", self.get_pos()))

		envshell_service.connect(
			"dock-apps-changed",
			lambda _, apps: self.dock_apps_changed(apps),
		)

		self.dock_box = Box(
			orientation=self.get_orientation(),
			name="dock-box",
			spacing=3,
			children=[],
			style=f"""
			border-radius: {0 if c.get_rule('Dock.mode') == 'full' else 20}px;
			""",
			h_expand=True,
			v_expand=True,
			h_align="fill" if c.get_rule("Dock.mode") == "full" else "center",
			v_align="fill" if c.get_rule("Dock.mode") == "full" else "center",
		)

		self.dock_event_box = EventBox()
		self.dock_event_box.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
		self.dock_event_box.connect("motion-notify-event", self._start_zoom)
		self.dock_event_box.connect("enter-notify-event", self._start_zoom)
		self.dock_event_box.connect("leave-notify-event", self._start_zoom)
		self.dock_event_box.add(self.dock_box)
		self.dock_event_box.connect("enter-notify-event", self.update_hover)
		self.dock_event_box.connect("leave-notify-event", self.update_hover)

		self.connect("size-allocate", self.update_size)
		self.update_size(None)

		self.hover_activator = EventBox()
		self.hover_activator.set_size_request(-1, 1)
		self.hover_activator.connect("enter-notify-event", self.update_hover)
		self.hover_activator.connect("leave-notify-event", self.update_hover)

		self.main_box = Box(orientation="v", children=[self.dock_event_box, self.hover_activator])
		self.add(self.main_box)

		self.connection = get_hyprland_connection()

		if self.connection.ready:
			self.refresh_apps()
			GLib.timeout_add(500, self._hide)
		else:
			self.connection.connect("event::ready", lambda *_: self.refresh_apps())
			self.connection.connect("event::ready", lambda *_: self._hide())

		for event in (
			"activewindow",
			"openwindow",
			"closewindow",
			"changefloatingmode",
			"workspace",
			"movewindow",
			"fullscreen",
			"windowtitle",
			"focusedmon",
			"monitoradded",
			"monitorremoved",
		):
			self.connection.connect(f"event::{event}", lambda *_: self._schedule_refresh())

		self._game_client = GameClient()
		self.connect("destroy", self._game_client.stop)
		GLib.timeout_add(100, self.visibility_tick)
		GLib.timeout_add(750, self._geometry_tick)

	def _schedule_refresh(self):
		if not self._refresh_pending:
			self._refresh_pending = GLib.timeout_add(65, self._flush_refresh)
		return False

	def _flush_refresh(self):
		self._refresh_pending = 0
		if self.connection.ready:
			self.refresh_apps()
		return False

	def _update_visibility_geometry(self, windows=None):
		# Periodic geometry checks catch moving/resizing floating windows;
		# unlike refresh_apps, this never renders or changes application focus.
		try:
			if windows is None:
				windows = json.loads(self.connection.send_command("j/clients").reply.decode())
			monitors = json.loads(self.connection.send_command("j/monitors").reply.decode())
			if not isinstance(windows, list) or not isinstance(monitors, list):
				return
			geometry = None
			if self.get_window() is not None:
				display = self.get_display()
				gdk_monitor = display.get_monitor_at_window(self.get_window())
				if gdk_monitor is not None:
					g = gdk_monitor.get_geometry()
					geometry = (g.x, g.y, g.width, g.height)
			monitor = select_monitor(monitors, geometry)
			if monitor is None:
				return
			rect = dock_rect(monitor, self.get_allocated_width(), self.get_allocated_height(),
				int(c.get_rule("Dock.gap")), c.get_rule("Dock.position"),
				c.get_rule("Dock.mode") == "full")
			occupied, fullscreen, collision = visibility_geometry(monitor, windows, rect)
			if collision != self._overlap:
				self.last_hovered = datetime.now()
			self._has_windows, self._fullscreen, self._overlap = occupied, fullscreen, collision
			self._last_geometry_check = time.monotonic()
		except (AttributeError, ValueError, OSError, TypeError, KeyError):
			# Keep the last valid state if the IPC response is incomplete.
			return

	def _geometry_tick(self):
		# Keep the existing fast geometry cadence while occupied; an idle desktop
		# has no moving windows, so events plus a 3 s fallback are sufficient.
		interval = .75 if self._has_windows and c.get_rule("Dock.autohide") else 3.0
		if self.connection.ready and time.monotonic() - self._last_geometry_check >= interval - .03:
			self._update_visibility_geometry()
		return True

	def _animate_details(self, dt):
		alive = False
		now = time.monotonic()
		for icon in self._zoom_areas:
			opacity, bounce, pulse, animating = motion_values(
				now, self._appeared.get(icon.key), self._launched.get(icon.key))
			icon.set_motion(opacity, bounce, pulse)
			alive |= animating
		for key, (widget, value, target) in list(self._indicator_anim.items()):
			previous = value
			delta = target - value
			if abs(delta) > .015:
				value += delta * (1 - math.exp(-dt / .055))
				alive = True
			else:
				value = target
			if value != previous:
				widget.set_opacity(value)
			self._indicator_anim[key] = (widget, value, target)
		self._appeared = {key: start for key, start in self._appeared.items() if now-start < .18}
		self._launched = {key: start for key, start in self._launched.items() if now-start < .35}
		return alive

	def _fade_removed(self, keys, payload):
		rows = [self._item_widgets[key] for key in keys if key in self._item_widgets]
		if not rows:
			return False
		self._exit_pending = payload
		for row in rows:
			row.set_sensitive(False)
		start = time.monotonic()
		def tick():
			t = min(1.0, (time.monotonic() - start) / .15)
			for row in rows:
				row.set_opacity((1-t)**2)
			if t < 1.0:
				return True
			latest, self._exit_pending = self._exit_pending, None
			self._rendered_keys.difference_update(keys)
			self.dock_apps_changed(latest)
			return False
		GLib.timeout_add(16, tick)
		return True

	def _activate_dock_button(self, button, app, running):
		# Gtk's normal click remains available, but never launch on a drag release.
		if self._dragging is not None or time.monotonic() < self._drag_guard:
			return
		if running:
			self.focus_app(button)
		else:
			self.launch_dock_app(app)

	def _enable_reorder(self, button, app, group, icon):
		targets = [Gtk.TargetEntry.new("application/x-envshell-dock-order", Gtk.TargetFlags.SAME_APP, 0)]
		button.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, targets, Gdk.DragAction.MOVE)
		button.drag_dest_set(Gtk.DestDefaults.ALL, targets, Gdk.DragAction.MOVE)
		button.connect("drag-begin", self._drag_begin, app, group, icon)
		button.connect("drag-data-get", self._drag_data_get, app)
		button.connect("drag-data-received", self._drag_received, app, group)
		button.connect("drag-end", self._drag_end)

	def _drag_begin(self, button, context, app, group, icon):
		self._dragging = (app, group)
		self._drag_pending = False
		button.set_opacity(.42)
		if isinstance(icon, DockZoomIcon) and icon.pixbuf is not None:
			try:
				pixbuf = icon.pixbuf.scale_simple(int(icon.peak), int(icon.peak), GdkPixbuf.InterpType.BILINEAR)
				Gtk.drag_set_icon_pixbuf(context, pixbuf, int(icon.peak/2), int(icon.peak/2))
			except (AttributeError, TypeError, ValueError):
				pass
		# Freeze magnification for predictable drop targets and defer rerenders.
		if self._zoom_tick_id is not None:
			self.dock_box.remove_tick_callback(self._zoom_tick_id)
			self._zoom_tick_id = None
			self._zoom_time = None

	def _drag_data_get(self, button, context, selection, info, timestamp, app):
		selection.set(selection.get_target(), 8, app.encode("utf-8"))

	def _drag_received(self, button, context, x, y, selection, info, timestamp, target, group):
		success = False
		try:
			source = bytes(selection.get_data() or b"").decode("utf-8")
			if self._dragging == (source, group) and not self._fullscreen:
				after = (x > button.get_allocated_width()/2 if self.get_orientation() == "horizontal"
					else y > button.get_allocated_height()/2)
				success = self._reorder(source, target, group, after)
		except (AttributeError, UnicodeError, TypeError, OSError, ValueError) as e:
			logger.warning(f"[Dock] No se pudo reordenar: {e}")
		Gtk.drag_finish(context, success, False, timestamp)

	def _reorder(self, source, target, group, after):
		if group == "pinned":
			items = list(self.favorites())
			if source not in items or target not in items:
				return False
			result = move_relative(items, source, target, after)
			if result != items:
				self._order.save(result)
				self._pinned_order = result
		else:
			items = list(self._running_order)
			if source not in items or target not in items:
				return False
			self._running_order = move_relative(items, source, target, after)
		self._drag_pending = True
		return True

	def _drag_end(self, button, context):
		button.set_opacity(1)
		self._dragging = None
		self._drag_guard = time.monotonic() + .12
		self.last_hovered = datetime.now()
		if self._drag_pending:
			self._drag_pending = False
			self.dock_apps_changed(self._last_apps or "[]")
		self._start_zoom()

	def visible_margin(self):
		gap = 0 if c.get_rule("Dock.mode") == "full" else max(0, int(c.get_rule("Dock.gap")))
		return (gap, gap, gap, gap)

	def visibility_tick(self):
		full = bool(game_state.hide_dock or (self._fullscreen and c.get_rule("Dock.hide-on-fullscreen")))
		hovered = self.dock_event_box.is_hovered() or self.hover_activator.is_hovered()
		if hovered:
			self.last_hovered = datetime.now()
		delay = int(c.get_rule("Dock.lazy-time")) / 1000
		elapsed = (datetime.now() - self.last_hovered).total_seconds()
		if full:
			if self._context_menu is not None:
				self._context_menu.popdown()
			want_hidden = True
		elif self._context_menu is not None or self._dragging is not None:
			want_hidden = False
		elif not c.get_rule("Dock.autohide") or (c.get_rule("Dock.show-on-workspace") and not self._overlap):
			want_hidden = False
		else:
			want_hidden = not hovered and elapsed >= delay
		if self.is_hidden != want_hidden or self._fullscreen_hidden != full:
			self.is_hidden = want_hidden
			self._fullscreen_hidden = full
			self._hide()
			self._start_zoom()
		return True

	def update_hover(self, *_):
		self.last_hovered = datetime.now()
		if self.is_hidden and not game_state.hide_dock and not (self._fullscreen and c.get_rule("Dock.hide-on-fullscreen")):
			self.is_hidden = False
			self._hide()

	def _hide(self, *_):
		margin = self.visible_margin()
		if self.is_hidden:
			a = self.get_allocation()
			peek = 0 if self._fullscreen_hidden else 1
			if c.get_rule("Dock.position") == "bottom":
				margin = (0, 0, -max(0, a.height - peek), 0)
			elif c.get_rule("Dock.position") == "left":
				margin = (0, 0, 0, -max(0, a.width - peek))
			else:
				margin = (0, -max(0, a.width - peek), 0, 0)
		if margin != self._last_margin:
			self._last_margin = margin
			def apply_margin():
				# A later visibility event may have superseded this one.
				if self._last_margin == margin:
					self.set_property("margin", margin)
				return False
			GLib.idle_add(apply_margin)
		return False

	def update_size(self, *_):
		envshell_service.dock_width = self.get_allocation().width
		envshell_service.dock_height = self.get_allocation().height
		if self.is_hidden:
			self._hide()
	def get_pos(self):
		pos = c.get_rule("Dock.position")
		full = c.get_rule("Dock.mode") == "full"
		if full:
			if pos == "bottom": pos = "bottom left right center"
			elif pos == "left": pos = "left top bottom center"
			elif pos == "right": pos = "right top bottom center"
		else:
			if pos == "bottom": pos = "bottom center"
			elif pos == "left": pos = "left center"
			elif pos == "right": pos = "right center"
		return pos
	def get_orientation(self):
		pos = c.get_rule("Dock.position")
		orientation = "horizontal"
		if pos == "bottom": orientation = "horizontal"
		elif pos == "left": orientation = "vertical"
		elif pos == "right": orientation = "vertical"
		return orientation


	def make_zoom_icon(self, app, desktop_id=None):
		base = max(24, min(64, round(c.get_rule("Dock.size") * 33)))
		if self.get_orientation() != "horizontal" or c.get_rule("Dock.mode") == "full":
			return Image(pixbuf=self._catalog.icon(app, base, desktop_id), size=base, name="dock-app-icon")
		peak = round(base * 1.48)
		key = str(app).casefold()
		cache_key = (key, peak, desktop_id)
		if cache_key not in self._zoom_cache:
			if len(self._zoom_cache) >= 64:
				self._zoom_cache.pop(next(iter(self._zoom_cache)))
			self._zoom_cache[cache_key] = self._catalog.icon(app, peak * 2, desktop_id)
		icon = DockZoomIcon(key, self._zoom_cache[cache_key], base, peak, self._zoom_memory.get(key, base))
		self._zoom_areas.append(icon)
		return icon

	def _make_utility(self, kind):
		base = max(24, min(64, round(c.get_rule("Dock.size") * 33)))
		key = "envshell-utility:" + kind
		if self.get_orientation() == "horizontal" and c.get_rule("Dock.mode") != "full":
			peak = round(base * 1.48)
			pixbuf = dock_utilities.artwork(kind, peak * 2)
			icon = DockZoomIcon(key, pixbuf, base, peak, self._zoom_memory.get(key, base))
			self._zoom_areas.append(icon)
		else:
			icon = Image(pixbuf=dock_utilities.artwork(kind, base), size=base, name="dock-app-icon")
		button = Button(child=icon, style_classes=("dock-app-button",),
		                h_align="center", v_align="center",
		                tooltip_text="Descargas" if kind == "downloads" else "Papelera",
		                on_clicked=lambda *_: dock_utilities.open_utility(kind))
		if isinstance(icon, DockZoomIcon):
			for signal in ("motion-notify-event", "enter-notify-event", "leave-notify-event"):
				button.connect(signal, self._start_zoom)
		spacer = Box(size=(4, 4), h_align="center")
		return Box(orientation="vertical", spacing=3, children=[button, spacer])

	def _start_zoom(self, *_):
		if self._context_menu is None and self._dragging is None and (self._zoom_areas or self._indicator_anim) and self._zoom_tick_id is None and self.dock_box.get_mapped():
			self._zoom_time = None
			self._frame_gate.reset()
			self._zoom_tick_id = self.dock_box.add_tick_callback(self._animate_zoom)
		return False

	def _zoom_target(self, icon, pointer_x):
		if pointer_x is None:
			return icon.base
		xy = icon.translate_coordinates(self.dock_box, 0, 0)
		if not xy or (len(xy) == 3 and not xy[0]):
			return icon.base
		# GI may return (x, y) or (success, x, y).
		center = xy[-2] + icon.get_allocated_width() / 2.0
		distance = abs(pointer_x - center)
		radius = icon.base * 2.5
		weight = math.cos(min(1.0, distance / radius) * math.pi / 2.0) ** 2
		return icon.base + (icon.peak - icon.base) * weight

	def _animate_zoom(self, widget, frame_clock, *_):
		now = frame_clock.get_frame_time()
		if not self._frame_gate.allow(now):
			return True
		dt = min(0.05, max(0.001, (now - self._zoom_time) / 1_000_000)) if self._zoom_time is not None else 1/60
		self._zoom_time = now
		ptr = None
		if not self.is_hidden and c.get_rule("Dock.magnification") is not False:
			x, y = self.dock_box.get_pointer()
			if 0 < x < self.dock_box.get_allocated_width() and 0 < y < self.dock_box.get_allocated_height():
				ptr = x
		# Time-based easing: the animation speed is independent of refresh rate.
		factor = 1.0 - math.exp(-dt / 0.048)
		animating = False
		for icon in self._zoom_areas:
			target = self._zoom_target(icon, ptr)
			delta = target - icon.extent
			if abs(delta) > 0.18:
				icon.set_extent(icon.extent + delta * factor)
				animating = True
			else:
				icon.set_extent(target)
		animating |= self._animate_details(dt)
		# Stop frame callbacks when settled or no icons are present.
		if not animating:
			self._zoom_tick_id = None
			self._zoom_time = None
		return animating

	def focus_app(self, b):
		hypr_window("focuswindow", b.get_name())

	def favorites(self):
		favorites = self._pins.effective(c.get_rule("Dock.pinned"))
		return {app: favorites[app] for app in ordered(favorites, self._pinned_order)}

	def _favorite_spec(self, app):
		return next((v for k, v in self.favorites().items() if k.casefold() == app.casefold()), None)

	def launch_app(self, b):
		self.launch_dock_app(b.get_name())

	def launch_dock_app(self, app):
		spec = self._favorite_spec(app)
		self._launched[app.casefold()] = time.monotonic()
		self._start_zoom()
		try:
			if isinstance(spec, str):
				# Preserve existing commands explicitly configured by the user.
				hypr_launch(spec)
			else:
				self._catalog.launch(app, spec.get("desktop_id") if isinstance(spec, dict) else None)
		except Exception as e:
			logger.warning(f"[Dock] No se pudo abrir {app}: {e}")

	def _pin_app(self, app, desktop_id):
		try:
			self._pins.set(app, desktop_id)
			self.dock_apps_changed(self._last_apps or "[]")
		except (OSError, ValueError) as e:
			logger.warning(f"[Dock] No se pudieron guardar favoritos: {e}")

	def _app_windows(self, app):
		windows = []
		for window in self.fetch_clients():
			name = window.get("initialClass") or window.get("class") or window.get("title") or "Unknown"
			address = str(window.get("address", ""))
			if name.casefold() == app.casefold() and re.fullmatch(r"0x[0-9a-fA-F]+", address) and window.get("mapped", True):
				windows.append(window)
		return windows

	def _dispatch_window(self, action, address, app):
		if action not in ("focuswindow", "closewindow") or not re.fullmatch(r"0x[0-9a-fA-F]+", str(address)):
			return
		# Do not close/focus a stale address that no longer belongs to this app.
		if not any(w.get("address") == address for w in self._app_windows(app)):
			return
		hypr_window(action, address)

	def _menu_closed(self, menu, *_):
		if self._context_menu is not menu:
			return
		self._context_menu = None
		self.last_hovered = datetime.now()
		pending, self._menu_pending = self._menu_pending, None
		if pending is not None:
			self.dock_apps_changed(self._last_apps or pending)
		self._start_zoom()
		GLib.idle_add(menu.destroy)

	def _new_menu(self):
		menu = Gtk.Menu()
		menu.get_style_context().add_class("env-dock-context")
		return menu

	def show_context_menu(self, button, event, app, address):
		if event.button != 3:
			return False
		if self._context_menu is not None:
			self._context_menu.popdown()
		menu = self._new_menu()
		self._context_menu = menu
		menu.connect("deactivate", self._menu_closed)
		self.last_hovered = datetime.now()
		if self._zoom_tick_id is not None:
			self.dock_box.remove_tick_callback(self._zoom_tick_id)
			self._zoom_tick_id = None
			self._zoom_time = None

		def add(label, callback, sensitive=True, target=None):
			item = Gtk.MenuItem.new_with_label(label)
			item.set_sensitive(sensitive)
			if sensitive:
				item.connect("activate", lambda *_: callback())
			(menu if target is None else target).append(item)
			return item

		spec = self._favorite_spec(app)
		info = self._catalog.by_desktop_id(spec["desktop_id"]) if isinstance(spec, dict) else self._catalog.resolve(app)
		can_launch = bool(isinstance(spec, str) or info)
		windows = self._app_windows(app)
		if windows:
			if len(windows) == 1:
				addr = windows[0]["address"]
				add("Mostrar ventana", lambda: self._dispatch_window("focuswindow", addr, app))
			else:
				sub = self._new_menu()
				for w in windows:
					addr = w["address"]
					label = str(w.get("title") or app).replace("\n", " ")[:72]
					add(label, lambda a=addr: self._dispatch_window("focuswindow", a, app), target=sub)
				item = Gtk.MenuItem.new_with_label(f"Ventanas ({len(windows)})")
				item.set_submenu(sub)
				menu.append(item)
		add("Abrir aplicación" if not windows else "Abrir otra instancia", lambda: self.launch_dock_app(app), can_launch)
		menu.append(Gtk.SeparatorMenuItem.new())
		if spec is not None:
			add("Quitar del dock", lambda: self._pin_app(app, None))
		else:
			desktop_id = info.get_id() if info else None
			can_pin = bool(desktop_id and desktop_id.endswith(".desktop"))
			add("Mantener en el dock" if can_pin else "Sin entrada de escritorio", lambda: self._pin_app(app, desktop_id), can_pin)
		if windows:
			menu.append(Gtk.SeparatorMenuItem.new())
			if len(windows) == 1:
				addr = windows[0]["address"]
				add("Cerrar ventana", lambda a=addr: self._dispatch_window("closewindow", a, app))
			else:
				sub = self._new_menu()
				for w in windows:
					label = str(w.get("title") or app)[:72]
					add(label, lambda a=w["address"]: self._dispatch_window("closewindow", a, app), target=sub)
				item = Gtk.MenuItem.new_with_label("Cerrar ventana…")
				item.set_submenu(sub)
				menu.append(item)
		menu.show_all()
		menu.popup_at_widget(button, Gdk.Gravity.NORTH, Gdk.Gravity.SOUTH, event)
		return True


	def dock_apps_changed(self, apps):
		old_indicators = {}
		def create_button(icon, app, address, active, running, tooltip, group):
			button = Button(
				child=icon,
				name=address if running else app,
				style_classes=("active" if active else "", "dock-app-button", "running" if running else ""),
				h_align="center",
				v_align="center",
				on_clicked=lambda b: self._activate_dock_button(b, app, running),
				tooltip_text=tooltip,
			)
			button.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
			button.connect("button-press-event", self.show_context_menu, app, address)
			if isinstance(icon, DockZoomIcon):
				for signal in ("motion-notify-event", "enter-notify-event", "leave-notify-event"):
					button.connect(signal, self._start_zoom)
			self._enable_reorder(button, app, group, icon)
			color = "#91d9e8" if active else "#a3a7ad"
			indicator = Box(size=(4, 4), name="dock-app-indicator", h_align="center", v_align="center",
			                style=f"background-color: {color}; border-radius: 3px;")
			key = app.casefold()
			target = 1.0 if active else .72 if running else 0.0
			value = old_indicators.get(key, target if self._rendered_keys is None else 0.0)
			indicator.set_opacity(value)
			self._indicator_anim[key] = (indicator, value, target)
			row = Box(orientation="vertical", spacing=3, children=[button, indicator])
			self._item_widgets[key] = row
			return row

		def render(payload):
			nonlocal old_indicators
			if self._dragging is not None:
				self._drag_pending = True
				return False
			if self._context_menu is not None:
				self._menu_pending = payload
				return False
			try:
				apps = ast.literal_eval(payload)
			except (SyntaxError, ValueError, TypeError):
				return False
			if not isinstance(apps, list) or any(not isinstance(item, (list, tuple)) or len(item) != 5 for item in apps):
				return False
			favorites = self.favorites()
			lookup = {app[0].casefold(): app for app in apps}
			keys = set(lookup) | {app.casefold() for app in favorites}
			if self._exit_pending is not None:
				self._exit_pending = payload
				return False
			removed = (self._rendered_keys or set()) - keys
			if removed and not self.is_hidden and self.dock_box.get_mapped():
				if self._fade_removed(removed, payload):
					return False
			old_indicators = {key: value for key, (_, value, _) in self._indicator_anim.items()}
			self._indicator_anim = {}
			self._item_widgets = {}
			if self._rendered_keys is not None:
				now = time.monotonic()
				for key in keys - self._rendered_keys:
					self._appeared[key] = now
			self._zoom_memory = {icon.key: icon.extent for icon in self._zoom_areas}
			self._zoom_areas = []
			self.dock_box.children = []
			for app, spec in favorites.items():
				record = lookup.pop(app.casefold(), None)
				address = record[3] if record else None
				active = bool(record and record[4])
				desktop_id = spec.get("desktop_id") if isinstance(spec, dict) else None
				icon = self.make_zoom_icon(app, desktop_id)
				tooltip = self._catalog.name(app, desktop_id)
				self.dock_box.add(create_button(icon, app, address, active, bool(record), tooltip, "pinned"))
			if favorites and lookup:
				self.dock_box.add(Box(orientation="horizontal", name="dock-seperator", h_expand=False, v_expand=True))
			remaining = {record[0]: record for record in lookup.values()}
			self._running_order = ordered(remaining, self._running_order)
			for app in self._running_order:
				app, pid, title, address, active = remaining[app]
				icon = self.make_zoom_icon(app)
				tooltip = self._catalog.name(app)
				self.dock_box.add(create_button(icon, app, address, active, True, tooltip, "running"))
			if self._utility_kinds:
				if favorites or remaining:
					self.dock_box.add(Box(orientation="horizontal", name="dock-seperator", h_expand=False, v_expand=True))
				for kind in self._utility_kinds:
					self.dock_box.add(self._make_utility(kind))
			self._rendered_keys = keys
			self.dock_box.show_all()
			self._animate_details(0.0)
			self._start_zoom()
			return False
		GLib.idle_add(render, apps)

	def format_window(self, title, wmclass):
		return app_name_class.format_app_name(title, wmclass, False)
	def refresh_apps(self):
		try:
			windows = json.loads(self.connection.send_command("j/clients").reply.decode())
			active_id = json.loads(self.connection.send_command("j/activeworkspace").reply.decode()).get("id")
			focused = self.get_focused_window()
		except (ValueError, AttributeError, OSError):
			return
		if active_id is None or not isinstance(windows, list):
			return
		visible = [w for w in windows if w.get("mapped", True) and not w.get("hidden", False)]
		current = [w for w in visible if w.get("workspace", {}).get("id") == active_id]
		self._update_visibility_geometry(windows)

		grouped = {}
		for window in visible:
			app = window.get("initialClass") or window.get("class") or window.get("title") or "Unknown"
			workspace = window.get("workspace", {}).get("id")
			if c.is_window_ignored(wmclass=app.lower()) or c.is_window_ignored(wmclass=app) or c.is_workspace_ignored(id_=workspace):
				continue
			address = window.get("address", "")
			if not address:
				continue
			active = address == focused
			item = [app, window.get("pid"), str(window.get("title", "")), address, active]
			# One icon per app; prefer its focused window, then the current workspace.
			priority = (active, workspace == active_id)
			key = app.casefold()
			if key not in grouped or priority > grouped[key][0]:
				grouped[key] = (priority, item)
		open_apps = sorted((item for _, item in grouped.values()), key=lambda x: x[0].casefold())
		payload = str(open_apps)
		# Titles/PIDs are not rendered by the dock; the context menu queries live
		# clients when opened. Only changes that affect rows or focus need a rebuild.
		signature = tuple((item[0], item[3], bool(item[4])) for item in open_apps)
		self._last_apps = payload
		if signature != self._last_signature:
			self._last_signature = signature
			envshell_service.dock_apps = payload
	def fetch_clients(self):
		"""Retrieve open windows from Hyprland."""
		try: return json.loads(self.connection.send_command("j/clients").reply.decode())
		except json.JSONDecodeError: return []
	def fetch_clients_current_workspace(self):
		"""Retrieve open windows from Hyprland."""
		try:
			clients   = json.loads(self.connection.send_command("j/clients").reply.decode())
			workspace = json.loads(self.connection.send_command("j/activeworkspace").reply.decode())
			return [client for client in clients if client["workspace"]["id"] == workspace["id"]]
		except json.JSONDecodeError: return []
	def get_focused_window(self):
		"""Get the currently focused window's address."""
		try: return json.loads(self.connection.send_command("j/activewindow").reply.decode()).get("address", "")
		except json.JSONDecodeError:return ""
