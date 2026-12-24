# Modified for the independent Rafruwu EnvShell adaptation (2026). See repository NOTICE and CREDITS.md; original notices retained.
import threading
import subprocess
import time
import cairo
import sys
import os

from fabric import Application
from fabric.widgets.button import Button
from fabric.widgets.label import Label
from fabric.widgets.shapes import Corner
from fabric.widgets.svg import Svg
from fabric.widgets.box import Box
from fabric.widgets.centerbox import CenterBox
from fabric.widgets.wayland import WaylandWindow as Window
from gi.repository import GLib, GtkLayerShell # type: ignore

from styledwidgets.styled import styler, style_dict
from styledwidgets.agents import colors, borderradius, transitions, margins, paddings
from styledwidgets.types import rem, px

from config.c import c
from gi.repository import Gtk, Gdk
from .notch_media import (ArtworkLoader, read_track, send_media_command,
                          track_key, estimate_position, format_time, send_seek)
from .notch_wave import AudioMeter, ZERO
from .notch_workspaces import WorkspaceSwitcher
from .fullscreen import FullscreenObserver, mode as fullscreen_mode, visible as fullscreen_visible
from gi.repository import GdkPixbuf
from utils.functions import get_from_socket
from utils.perf_wake import WakeBus
from utils.envgame_bus import game_state
from utils.desktop_capture import capture_state
from utils.notch_osd import notch_osd, NotchOsdRow
from gi.repository import Gdk

class NotchCorner(Box):
	def __init__(self, corner, size=20):
		super().__init__(
			name="corner-container",
			children=Corner(
				name="notch-corner",
				style=styler({
					"default": style_dict(
						background_color=colors.black,
						transition=transitions.normal
					),
					".hide ->": style_dict(
						background_color=colors.transparent,
					)
				}),
				orientation=corner,
				size=size,
			),
		)

class EnvNotch(Window):
	"""Desktop Notch for envshell"""
	def __init__(self, **kwargs):
		super().__init__(
			layer="overlay",
			title="envshell",
			anchor="top center",
			exclusivity="none",
			name="env-notch",
			all_visible=True,
			visible=True,
			**kwargs,
		)

		GtkLayerShell.set_exclusive_zone(self, -1)

		self.hidden = False
		self._fullscreen = False
		self._screen_hidden = False
		self._monitor_geometry = None
		self._fullscreen_mode = fullscreen_mode(c.get_rule("Notch.fullscreen-mode", "hide"))

		self.corner_left = Box(
			name="notch-corner-left",
			orientation="h",
			v_align="start",
			h_align="start",
			children=[
				NotchCorner("top-right", 5)
			]
		)

		self.corner_right = Box(
			name="notch-corner-right",
			orientation="h",
			v_align="start",
			h_align="start",
			children=[
				NotchCorner("top-left", 5)
			]
		)

		self.button = Button(
			name="notch-button",
			h_align="fill",
			h_expand=True,
			v_expand=True,
			on_clicked=self.toggle_notch,
		)

		self.smode = get_from_socket()[0]

		self.notch_indicators = WorkspaceSwitcher()

		self.media_label = Label(
			label="",
			name="notch-media-label",
			ellipsization="end",
			max_chars_width=30,
			style='color: #f5f5f5; font-family: "Adwaita Sans", sans-serif; font-size: 13px;',
		)

		self.media_cover = Gtk.Image()
		self.media_cover.set_no_show_all(True)
		self.media_cover.hide()

		self.media_box = Box(
			orientation="h",
			spacing=7,
			h_align="center",
			v_align="center",
			children=[self.media_cover, self.media_label],
		)
		self.button.add(self.media_box)
		self.button.set_style("padding: 0 6px; min-height: 0; background: transparent; border: none;")
		self.notch_indicators.set_hexpand(False)

		self._notch_width = 150
		self._target_width = 150
		self._animation_id = 0
		self._animation_from = 150
		self._animation_started = 0.0
		self._track = None
		self._cover_pixbuf = None
		self._artwork = ArtworkLoader(self.receive_artwork)
		self._available_track = None
		self._hovered = False
		self._leave_timer = 0
		self.media_controls = self.build_media_controls()
		self.media_controls.set_no_show_all(False)
		self.media_controls.show_all()
		self.media_controls.set_sensitive(False)
		self._meter = AudioMeter()
		self._wave_levels = ZERO
		self._wave_drawn = {}
		self._wave_tick_id = 0
		self._details_open = False
		self._details_close_id = 0
		self._progress_timer = 0
		self._seek_drag = None
		self._seek_drag_last = 0.0
		self._seek_pending = None
		self._seek_serial = 0
		self._seek_lock = threading.Lock()
		self._progress_fraction = 0.0
		self._progress_available = False
		self._compact_wave = self.make_wave(30, 14)
		self._compact_wave.set_opacity(0.0)
		self._expanded_wave = self.make_wave(74, 28)
		self._large_cover = Gtk.Image()
		self._large_cover.set_size_request(64, 64)
		self.clear_large_cover()

		self.compact_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
		self.compact_row.set_size_request(-1, 24)
		self.compact_row.pack_start(self.button, True, True, 0)
		self.compact_row.pack_start(self._compact_wave, False, False, 0)
		self._game_icon = Gtk.Image.new_from_icon_name("input-gaming-symbolic", Gtk.IconSize.MENU)
		self._game_icon.set_pixel_size(15)
		self._game_icon.get_style_context().add_class("envgame-notch-icon")
		self._game_icon.set_no_show_all(True)
		self._game_icon.set_tooltip_text("EnvGame activo")
		self._game_icon.hide()
		self.compact_row.pack_start(self._game_icon, False, False, 0)
		self._record_label = Gtk.Label()
		self._record_label.set_no_show_all(True)
		self._record_label.hide()
		self._record_timer = 0
		self.compact_row.pack_start(self._record_label, False, False, 2)
		self.compact_row.pack_start(self.notch_indicators, False, False, 0)
		self.osd_row = NotchOsdRow()
		self._osd_active = False
		self._osd_timer = 0

		details = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
		details.set_margin_start(14)
		details.set_margin_end(14)
		details.set_margin_top(4)
		details.set_margin_bottom(4)
		self.media_controls.set_halign(Gtk.Align.CENTER)
		details.pack_start(self._large_cover, False, False, 0)
		details.pack_start(self.media_controls, True, True, 0)
		details.pack_end(self._expanded_wave, False, False, 0)
		body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
		body.pack_start(details, False, False, 0)
		body.pack_start(self.build_progress(), False, False, 0)
		body.show_all()

		self.details_revealer = Gtk.Revealer()
		self.details_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
		self.details_revealer.set_transition_duration(220)
		self.details_revealer.add(body)
		self.details_revealer.set_reveal_child(False)
		self.details_revealer.set_no_show_all(True)
		self.details_revealer.hide()
		self.notch = Box(
			name="notch-content",
			orientation="v",
			h_expand=True,
			v_expand=True,
			style=styler({
				"default": style_dict(
					background_color=colors.black,
					transition=transitions.normal,
					border_radius=rem("0") + rem("0") + rem(".75") + rem(".75")
				),
				".hide ->": style_dict(
					background_color=colors.transparent,
				),
			}),
			children=[
				self.compact_row,
				self.osd_row,
				self.details_revealer,
			],
			size=(150, 24),
		)
		self.add_polish_styles()
		self._notch_frame = CenterBox(
			name="notch-box",
			orientation="h",
			h_align="center",
			v_align="start",
			style=styler(background_color=colors.transparent, border_radius=0),
			h_expand=True,
			v_expand=True,
			start_children=Box(children=[self.corner_left]),
			center_children=[self.notch],
			end_children=Box(children=[self.corner_right]),
		)
		self._surface_width = 450
		self._surface_height = 144
		self._input_shape_ok = True
		self._notch_canvas = Gtk.Fixed()
		self._notch_canvas.set_size_request(self._surface_width, self._surface_height)
		self._notch_canvas.put(self._notch_frame, 145, 0)
		self.children = [self._notch_canvas]
		self.set_size_request(self._surface_width, self._surface_height)
		self.resize(self._surface_width, self._surface_height)
		self._notch_frame.connect("size-allocate", self.on_frame_allocate)
		self.connect("map", lambda *_: self.position_notch())
		self.connect("destroy", lambda *_: self._meter.close())
		self._osd_connection = notch_osd.connect("present", self.show_notch_osd)
		self.connect("destroy", self.destroy_notch_osd)
		self.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
		self.connect("enter-notify-event", self.notch_enter)
		self.connect("leave-notify-event", self.notch_leave)
		self.show_all()
		self.details_revealer.hide()
		self.position_notch()
		self.start_update_thread()
		game_handler=game_state.connect("changed", self._game_changed)
		self.connect("destroy",lambda *_:game_state.disconnect(game_handler))
		self._record_handler = capture_state.connect("changed", self._recording_changed)
		self.connect("destroy", self._recording_destroy)
		self._fullscreen_observer = None
		if self._fullscreen_mode != "always":
			self._fullscreen_observer = FullscreenObserver(self._fullscreen_geometry, self._fullscreen_changed)
			self.connect("destroy", self._fullscreen_observer.close)

	def _fullscreen_geometry(self):
		# A hidden Wayland surface retains its last actual monitor geometry.
		try:
			if self.get_mapped() and self.get_window() is not None:
				monitor = self.get_display().get_monitor_at_window(self.get_window())
				if monitor is not None:
					g = monitor.get_geometry()
					self._monitor_geometry = (g.x, g.y, g.width, g.height)
		except (AttributeError, TypeError, RuntimeError):
			pass
		return self._monitor_geometry

	def _fullscreen_changed(self, fullscreen):
		changed = self._fullscreen != fullscreen
		self._fullscreen = fullscreen
		if changed and fullscreen and self._fullscreen_mode != "always":
			if self._leave_timer:
				GLib.source_remove(self._leave_timer)
				self._leave_timer = 0
			self._hovered = False
			self._seek_drag = None
			self.update_dynamic_notch(self.smode, self._available_track)
		self._apply_fullscreen_visibility()
		if changed and self.get_visible():
			self.position_notch()

	def _apply_fullscreen_visibility(self):
		show = fullscreen_visible(self._fullscreen_mode, self._fullscreen,
			self._osd_active, capture_state.active)
		changed = self._screen_hidden == show
		self._screen_hidden = not show
		if show != self.get_visible():
			if show:
				self.show()
			else:
				self.hide()
		if changed:
			self.sync_controls()

	def show_notch_osd(self, _bus, kind, level, muted):
		if kind not in ("volume", "brightness"):
			return
		if self._fullscreen and self._fullscreen_mode == "hide":
			return
		self._osd_active = True
		if self.hidden:
			self.remove_style_class("hide")
		self.osd_row.display(kind, level, muted)
		self.compact_row.hide()
		self.osd_row.show()
		if self._osd_timer:
			GLib.source_remove(self._osd_timer)
		self._osd_timer = GLib.timeout_add(1800, self.finish_notch_osd)
		self.update_dynamic_notch(self.smode, self._available_track)
		self._apply_fullscreen_visibility()

	def finish_notch_osd(self):
		self._osd_timer = 0
		self._osd_active = False
		self.osd_row.hide()
		self.compact_row.show()
		if self.hidden:
			self.add_style_class("hide")
		self.update_dynamic_notch(self.smode, self._available_track)
		self.render_media()
		self._apply_fullscreen_visibility()
		return False

	def destroy_notch_osd(self, *_):
		if self._osd_timer:
			GLib.source_remove(self._osd_timer)
			self._osd_timer = 0
		notch_osd.disconnect(self._osd_connection)

	def toggle_notch(self, b):
		if self.hidden:
			self.remove_style_class("hide")
			self.hidden = False
		else:
			self.add_style_class("hide")
			self.hidden = True

	def build_media_controls(self):
		def make_button(name, icon_name, command):
			image = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.MENU)
			image.set_pixel_size(16)
			image.show()
			button = Button(
				name=name,
				child=image,
				style="padding: 5px 5px; min-width: 20px; min-height: 0; border: none; background: transparent; color: #f5f5f5;",
				on_clicked=lambda *_: self.media_command(command),
			)
			return button, image

		previous, _ = make_button("notch-previous", "media-skip-backward-symbolic", "previous")
		play, self._play_icon = make_button("notch-play-pause", "media-playback-pause-symbolic", "play-pause")
		following, _ = make_button("notch-next", "media-skip-forward-symbolic", "next")
		controls = Box(
			name="notch-media-controls",
			orientation="h",
			spacing=10,
			h_align="end",
			v_align="center",
			children=[previous, play, following],
		)
		controls.set_no_show_all(True)
		controls.hide()
		return controls

	def media_command(self, command):
		track = self._available_track
		if not track:
			return
		threading.Thread(
			target=send_media_command,
			args=(track.player, command),
			daemon=True,
		).start()

	def notch_enter(self, _widget, _event):
		if self._fullscreen and self._fullscreen_mode != "always":
			return False
		if self._leave_timer:
			GLib.source_remove(self._leave_timer)
			self._leave_timer = 0
		if not self._hovered:
			self._hovered = True
			if hasattr(self, "_media_bus"):
				self._media_bus.wake.set()
			self.update_dynamic_notch(self.smode, self._available_track)
		return False

	def notch_leave(self, _widget, event):
		if event.detail == Gdk.NotifyType.INFERIOR:
			return False
		if self._leave_timer:
			GLib.source_remove(self._leave_timer)
		self._leave_timer = GLib.timeout_add(120, self.finish_notch_leave)
		return False

	def finish_notch_leave(self):
		self._leave_timer = 0
		if self._seek_drag is not None and time.monotonic() - self._seek_drag_last < 5.0:
			self._leave_timer = GLib.timeout_add(120, self.finish_notch_leave)
			return False
		self._seek_drag = None
		self._hovered = False
		self.update_dynamic_notch(self.smode, self._available_track)
		return False

	def make_wave(self, width, height):
		area = Gtk.DrawingArea()
		area.set_size_request(width, height)
		area.set_halign(Gtk.Align.CENTER)
		area.set_valign(Gtk.Align.CENTER)
		area.connect("draw", self.draw_wave)
		return area

	def draw_wave(self, widget, cr):
		width = widget.get_allocated_width()
		height = widget.get_allocated_height()
		gap = (width - 4.0) / len(self._wave_levels)
		cr.set_line_cap(cairo.LINE_CAP_ROUND)
		cr.set_line_width(min(4.0, gap * 0.55))
		for index, level in enumerate(self._wave_levels):
			x = 2.0 + (index + 0.5) * gap
			extent = 1.0 + level * max(0.0, height / 2.0 - 3.0)
			cr.set_source_rgba(0.57, 0.85, 0.91, 0.4 + level * 0.6)
			cr.move_to(x, height / 2.0 - extent)
			cr.line_to(x, height / 2.0 + extent)
			cr.stroke()
		return False

	def _recording_destroy(self, *_):
		capture_state.disconnect(self._record_handler)
		if self._record_timer:
			GLib.source_remove(self._record_timer)
			self._record_timer = 0

	def _recording_changed(self, *_):
		self._record_label.set_visible(capture_state.active)
		if self._record_timer:
			GLib.source_remove(self._record_timer)
			self._record_timer = 0
		if capture_state.active:
			self._recording_tick()
			self._record_timer = GLib.timeout_add_seconds(1, self._recording_tick)
		self.update_dynamic_notch(self.smode, self._available_track)
		self._apply_fullscreen_visibility()

	def _recording_tick(self):
		if not capture_state.active:
			self._record_timer = 0
			return False
		state = capture_state.status
		elapsed = max(0, int(time.monotonic() - capture_state.started))
		stamp = f"{elapsed//60:02d}:{elapsed%60:02d}" if state == "recording" else "…"
		self._record_label.set_markup(f'<span foreground="#ff626e">●</span> <small>{stamp}</small>')
		self._record_label.set_tooltip_text("EnvCapture · " + {"starting":"Preparando","recording":"Grabando","stopping":"Finalizando"}[state])
		return True

	def _game_changed(self, *_):
		self._game_icon.set_visible(game_state.active)
		s = game_state.state
		self._game_icon.set_tooltip_text("EnvGame activo" + ((" · " + s.game) if s.game else ""))
		self._compact_wave.set_visible(not game_state.reduce_motion)
		self._expanded_wave.set_opacity(0.0 if game_state.reduce_motion else 1.0)
		self.sync_controls()

	def wave_tick(self):
		if self._screen_hidden or game_state.reduce_motion or not (self._track and self._track.status == "Playing"):
			self._wave_tick_id = 0
			self._wave_levels = ZERO
			self._wave_drawn.clear()
			for wave in (self._compact_wave, self._expanded_wave):
				if wave.get_mapped():
					wave.queue_draw()
			return False
		target = self._meter.sample()
		self._wave_levels = tuple(
			old + (new - old) * (0.7 if new > old else 0.38)
			for old, new in zip(self._wave_levels, target)
		)
		# Keep CAVA at 30 FPS. Do not invalidate invisible waves or repaint
		# subpixel fluctuations; accumulate tiny differences against last paint.
		for wave in (self._compact_wave, self._expanded_wave):
			if not wave.get_mapped() or wave.get_opacity() <= .01:
				self._wave_drawn.pop(wave, None)
				continue
			previous = self._wave_drawn.get(wave)
			if previous is None or any(abs(a-b) >= .008 for a,b in zip(previous,self._wave_levels)):
				self._wave_drawn[wave] = self._wave_levels
				wave.queue_draw()
		return True

	def add_polish_styles(self):
		provider = Gtk.CssProvider()
		provider.load_from_data(b'''
		#notch-content.notch-expanded {
			border-bottom-left-radius: 18px;
			border-bottom-right-radius: 18px;
		}
		#notch-media-label.notch-expanded-label {
			font-size: 14px;
		}
		.notch-time {
			color: #bbbbbb;
			font-family: "Adwaita Sans", sans-serif;
			font-size: 10px;
		}
		''')
		for widget in (self.notch, self.media_label, self._time_elapsed, self._time_total):
			widget.get_style_context().add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
		self._polish_provider = provider

	def rounded_cover(self, pixbuf):
		size, radius = 64, 8
		pixbuf = pixbuf.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR)
		pixels = pixbuf.get_pixels()
		stride = pixbuf.get_rowstride()
		channels = pixbuf.get_n_channels()
		rgba = bytearray(size * size * 4)
		for y in range(size):
			for x in range(size):
				source = y * stride + x * channels
				dest = (y * size + x) * 4
				rgba[dest:dest + 3] = pixels[source:source + 3]
				dx = max(0.0, radius - x - 0.5, x + 0.5 - (size - radius))
				dy = max(0.0, radius - y - 0.5, y + 0.5 - (size - radius))
				coverage = max(0.0, min(1.0, radius + 0.5 - (dx * dx + dy * dy) ** 0.5))
				alpha = pixels[source + 3] if channels == 4 else 255
				rgba[dest + 3] = round(alpha * coverage)
		return GdkPixbuf.Pixbuf.new_from_bytes(
			GLib.Bytes.new(bytes(rgba)), GdkPixbuf.Colorspace.RGB,
			True, 8, size, size, size * 4)

	def build_progress(self):
		row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
		row.set_margin_start(14)
		row.set_margin_end(14)
		row.set_margin_bottom(9)
		self._time_elapsed = Gtk.Label(label="--:--")
		self._time_total = Gtk.Label(label="--:--")
		for label in (self._time_elapsed, self._time_total):
			label.set_width_chars(7)
			label.get_style_context().add_class("notch-time")
		self._time_elapsed.set_xalign(0)
		self._time_total.set_xalign(1)
		self._progress_area = Gtk.DrawingArea()
		self._progress_area.set_size_request(100, 16)
		self._progress_area.set_hexpand(True)
		self._progress_area.set_valign(Gtk.Align.CENTER)
		self._progress_area.set_tooltip_text("Click o arrastra para cambiar la posicion")
		self._progress_area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK |
			Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.POINTER_MOTION_MASK)
		self._progress_area.connect("draw", self.draw_progress)
		self._progress_area.connect("button-press-event", self.seek_press)
		self._progress_area.connect("motion-notify-event", self.seek_motion)
		self._progress_area.connect("button-release-event", self.seek_release)
		row.pack_start(self._time_elapsed, False, False, 0)
		row.pack_start(self._progress_area, True, True, 0)
		row.pack_start(self._time_total, False, False, 0)
		return row

	def draw_progress(self, widget, cr):
		width = max(8, widget.get_allocated_width())
		y = widget.get_allocated_height() / 2.0
		cr.set_line_cap(cairo.LINE_CAP_ROUND)
		cr.set_line_width(3)
		cr.set_source_rgba(0.24, 0.27, 0.30, 1.0)
		cr.move_to(4, y)
		cr.line_to(width - 4, y)
		cr.stroke()
		if self._progress_available:
			x = 4 + (width - 8) * self._progress_fraction
			cr.set_source_rgb(0.57, 0.85, 0.91)
			cr.move_to(4, y)
			cr.line_to(x, y)
			cr.stroke()
			cr.arc(x, y, 3.0, 0, 6.283185)
			cr.fill()
		return False

	def refresh_progress(self):
		track = self._available_track
		key = track_key(track)
		total = track.duration if track else None
		position = estimate_position(track)
		if self._seek_drag is not None:
			drag_key, fraction = self._seek_drag
			if key == drag_key and total:
				position = fraction * total
			else:
				self._seek_drag = None
		if self._seek_pending is not None and self._seek_drag is None:
			pending_key, seconds, deadline = self._seek_pending
			if key != pending_key or time.monotonic() > deadline or (
				position is not None and abs(position - seconds) < 1.5):
				self._seek_pending = None
			else:
				position = seconds
		self._progress_available = bool(total and position is not None)
		self._progress_fraction = max(0.0, min(1.0, position / total)) if self._progress_available else 0.0
		elapsed_text = format_time(position)
		total_text = format_time(total)
		if self._time_elapsed.get_text() != elapsed_text:
			self._time_elapsed.set_text(elapsed_text)
		if self._time_total.get_text() != total_text:
			self._time_total.set_text(total_text)
		self._progress_area.queue_draw()

	def progress_tick(self):
		if not self._details_open:
			self._progress_timer = 0
			return False
		self.refresh_progress()
		return True

	def seek_fraction(self, widget, event):
		return max(0.0, min(1.0, (event.x - 4) / max(1, widget.get_allocated_width() - 8)))

	def seek_press(self, widget, event):
		if event.button != 1 or not self._progress_available or not self._available_track:
			return False
		self._seek_pending = None
		self._seek_drag = (track_key(self._available_track), self.seek_fraction(widget, event))
		self._seek_drag_last = time.monotonic()
		self.refresh_progress()
		return True

	def seek_motion(self, widget, event):
		if self._seek_drag is None:
			return False
		if not event.state & Gdk.ModifierType.BUTTON1_MASK:
			self._seek_drag = None
			self.refresh_progress()
			return False
		self._seek_drag = (self._seek_drag[0], self.seek_fraction(widget, event))
		self._seek_drag_last = time.monotonic()
		self.refresh_progress()
		return True

	def seek_release(self, widget, event):
		if event.button != 1 or self._seek_drag is None:
			return False
		key = self._seek_drag[0]
		self._seek_drag = None
		track = self._available_track
		if track and track_key(track) == key and track.duration:
			seconds = self.seek_fraction(widget, event) * track.duration
			self._seek_pending = (key, seconds, time.monotonic() + 2.5)
			self._seek_serial += 1
			serial = self._seek_serial
			def worker():
				with self._seek_lock:
					if serial != self._seek_serial:
						return
					ok = send_seek(track, seconds)
				GLib.idle_add(self.seek_finished, serial, ok)
			threading.Thread(target=worker, daemon=True).start()
		self.refresh_progress()
		return True

	def seek_finished(self, serial, ok):
		if serial == self._seek_serial and not ok:
			self._seek_pending = None
			print("[Notch] El reproductor no acepto el cambio de posicion.")
			self.refresh_progress()
		return False

	def clear_large_cover(self):
		self._large_cover.set_from_icon_name("audio-x-generic-symbolic", Gtk.IconSize.DIALOG)
		self._large_cover.set_pixel_size(40)

	def sync_controls(self):
		track = self._track
		visible = bool(self._hovered and track and not self._osd_active)
		playing = bool(track and track.status == "Playing")
		visualizing = playing and not game_state.reduce_motion and not self._screen_hidden
		self._meter.set_active(visualizing)
		self._compact_wave.set_opacity(1.0 if visualizing and not visible else 0.0)
		self.media_cover.set_opacity(0.0 if visible else 1.0)
		if visualizing and not self._wave_tick_id:
			self._wave_tick_id = GLib.timeout_add(33, self.wave_tick)
		self.media_controls.set_sensitive(visible)
		if visible:
			icon = "media-playback-pause-symbolic" if playing else "media-playback-start-symbolic"
			self._play_icon.set_from_icon_name(icon, Gtk.IconSize.MENU)
			self._play_icon.set_pixel_size(16)
		# A paused track can start from 150px: wait for room before revealing.
		if visible and not self._details_open and self._notch_width < 340:
			return
		if visible == self._details_open:
			return
		self._details_open = visible
		if self._details_close_id:
			GLib.source_remove(self._details_close_id)
			self._details_close_id = 0
		if visible:
			self.notch.get_style_context().add_class("notch-expanded")
			self.media_label.get_style_context().add_class("notch-expanded-label")
			if not self._progress_timer:
				self._progress_timer = GLib.timeout_add(120, self.progress_tick)
			self.refresh_progress()
			self.details_revealer.show()
			self.details_revealer.set_reveal_child(True)
		else:
			self.details_revealer.set_reveal_child(False)
			self._details_close_id = GLib.timeout_add(250, self.finish_details_close)

	def finish_details_close(self):
		self._details_close_id = 0
		if not self._details_open:
			self.details_revealer.hide()
			self.notch.get_style_context().remove_class("notch-expanded")
			self.media_label.get_style_context().remove_class("notch-expanded-label")
			self.update_dynamic_notch(self.smode, self._available_track)
		return False

	def render_media(self):
		track = self._track
		if not track:
			self.media_label.set_text("")
			self.media_cover.hide()
			self.sync_controls()
			return

		title = GLib.markup_escape_text(track.title)
		artist = GLib.markup_escape_text(track.artist)
		markup = f'<span weight="semibold">{title}</span>'
		if artist:
			markup += f' <span foreground="#aaaaaa" weight="normal">· {artist}</span>'
		self.media_label.set_markup(markup)

		if self._cover_pixbuf is not None:
			self.media_cover.set_from_pixbuf(self._cover_pixbuf.scale_simple(18, 18, GdkPixbuf.InterpType.BILINEAR))
			self._large_cover.set_from_pixbuf(self.rounded_cover(self._cover_pixbuf))
			self.media_cover.show()
		else:
			self.media_cover.hide()
			self.clear_large_cover()

		self.sync_controls()

	def receive_artwork(self, url, pixbuf):
		if self._track and self._track.art_url == url:
			self._cover_pixbuf = pixbuf
			if self._notch_width == self._target_width:
				self.render_media()
		return False

	def update_dynamic_notch(self, smode, available_track):
		if smode != self.smode:
			self.smode = smode

		self._available_track = available_track
		track = available_track if (
			available_track and (available_track.status == "Playing" or self._hovered)
		) else None

		changed = track != self._track
		if changed:
			old_url = self._track.art_url if self._track else ""
			new_url = track.art_url if track else ""
			self._track = track
			if old_url != new_url:
				self._cover_pixbuf = None
				self.media_cover.clear()
				self.clear_large_cover()
				self.media_cover.hide()
				if new_url:
					self._artwork.request(new_url)

		self.sync_controls()
		# Let the vertical transition finish before shrinking below the card's minimum width.
		if self._osd_active:
			new_target = max(300, self._notch_width) if self.details_revealer.get_visible() else 300
		else:
			new_target = 440 if self._hovered and track else (340 if track or self.details_revealer.get_visible() else 150)
			if capture_state.active:
				new_target = min(440, new_target + 64)
		if new_target != self._target_width:
			self._animation_from = self._notch_width
			self._animation_started = time.monotonic()
			self._target_width = new_target
		if changed and (not track or self._notch_width == self._target_width):
			self.render_media()
		if self._notch_width != self._target_width and not self._animation_id:
			self._animation_id = GLib.timeout_add(16, self.animate_notch)

		return False

	def position_notch(self):
		width = self._notch_width
		frame_width = width + 10
		x = (self._surface_width - frame_width) // 2
		self.notch.set_size_request(width, 24)
		self._notch_frame.set_size_request(frame_width, 24)
		self._notch_canvas.move(self._notch_frame, x, 0)
		self.apply_input_shape(self._notch_frame.get_allocated_height())

	def on_frame_allocate(self, _frame, allocation):
		self.apply_input_shape(allocation.height)

	def apply_input_shape(self, height):
		frame_width = self._notch_width + 10
		x = (self._surface_width - frame_width) // 2
		height = max(24, min(self._surface_height, height))
		if self._input_shape_ok and self.get_realized():
			try:
				region = (cairo.Region() if self._fullscreen and self._fullscreen_mode != "always"
					else cairo.Region(cairo.RectangleInt(x, 0, frame_width, height)))
				self.input_shape_combine_region(region)
			except Exception as exc:
				self._input_shape_ok = False
				print(f"[Notch] No se pudo limitar la zona interactiva: {exc}", file=sys.stderr)

	def animate_notch(self):
		elapsed = max(0.0, time.monotonic() - self._animation_started)
		progress = min(1.0, elapsed / 0.22)
		eased = progress * progress * (3.0 - 2.0 * progress)
		width = round(self._animation_from + (self._target_width - self._animation_from) * eased)
		if width != self._notch_width:
			self._notch_width = width
			self.position_notch()

		if progress >= 1.0:
			self._animation_id = 0
			self.render_media()
			return False
		return True

	def start_update_thread(self):
		self._media_bus = WakeBus("media")
		self.connect("destroy", lambda *_: self._media_bus.close())

		def deliver(smode, track):
			if not self._media_bus.stop.is_set():
				self.update_dynamic_notch(smode, track)
			return False

		def run():
			last = None
			while not self._media_bus.stop.is_set():
				started = time.monotonic()
				self._media_bus.wake.clear()
				try:
					smode = get_from_socket()[0]
				except (IndexError, SystemExit):
					smode = self.smode
				available = self._available_track
				hovered = self._hovered
				preferred = available.player if hovered and available else None
				track = read_track(preferred)
				playing = bool(track and track.status == "Playing")
				signature = (smode, track, track.position if track else None)
				if signature != last or playing or hovered:
					GLib.idle_add(deliver, smode, track)
					last = signature
				delay = .8 if playing or hovered or not self._media_bus.ready else 3.0
				self._media_bus.wait(delay, started, minimum=.35)

		threading.Thread(target=run, daemon=True).start()
