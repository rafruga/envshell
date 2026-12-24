# Modified for the independent Rafruwu EnvShell adaptation (2026). See repository NOTICE and CREDITS.md; original notices retained.
import threading
import time
import math
import subprocess
import sys
from pathlib import Path
from loguru import logger
import gi # type: ignore

from fabric.core.service import Service, Signal, Property
from fabric.widgets.datetime import DateTime
from fabric.widgets.centerbox import CenterBox
from fabric.widgets.label import Label
from fabric.widgets.button import Button
from fabric.widgets.box import Box
from fabric.widgets.scale import Scale
from fabric.widgets.scale import ScaleMark
from fabric.widgets.svg import Svg
from widgets.panel_extras import TrayView
from utils.shell_icons import status_icon, update_status_icon
from fabric.hyprland.widgets import ActiveWindow
from fabric.widgets.wayland import WaylandWindow as Window
from fabric.utils import FormattedString, truncate
from fabric.hyprland.widgets import get_hyprland_connection
from fabric.utils.helpers import exec_shell_command_async, get_relative_path
from gi.repository import GLib, Gtk, GdkPixbuf # type: ignore

from gi.repository.GLib import idle_add # type: ignore

global envshell_service
from utils.roam import envshell_service, audio_service
from utils.app_scope import spawn_scoped
from utils.functions import app_name_class, create_socket_signal, get_socket_signal
from utils.hypr_actions import dispatch as hypr_dispatch
from widgets.envdropdown import EnvDropdown, dropdown_divider
from widgets.osd_widget import OsdWindow
from utils.notch_osd import notch_osd
from widgets.mousecapture import DropDownMouseCapture, MouseCapture

from modules.envcontrolcenter.envcontrolcenter import EnvControlCenter
from .about import About

from styledwidgets.styled import styler, style_dict
from styledwidgets.agents import margins, paddings, transitions, colors, shadows, borderradius, textsize
from styledwidgets.types import px, rem
from styledwidgets.color import alpha, hex

from modules.envlight.envlight import EnvLight
from modules.envsession import SessionMenu
from utils.session_actions import launch as launch_session
from utils.settings_store import value as settings_value, DATE_DEFAULT
from modules.envnoti.notification_store import notifications

from config.c import c

# Rafruwu panel polish v1
def _has_battery():
	try:
		return any((device / "type").read_text().strip() == "Battery"
			for device in Path("/sys/class/power_supply").iterdir()
			if (device / "type").is_file()
			and (not (device / "scope").is_file() or (device / "scope").read_text().strip() != "Device"))
	except OSError:
		return False

def _launch(args):
	try:
		spawn_scoped(args)
	except (OSError, ValueError) as exc:
		logger.warning(f"[Panel] No se pudo abrir la aplicación: {exc}")

def _window_action(expr):
	hypr_dispatch(expr)

def dropdown_option(self, label: str = "", keybind: str = "", on_click="echo \"EnvPanelDropdown Action\"", on_clicked=None):
	def on_click_subthread(button):
		envshell_service.current_dropdown = -1
		if on_clicked: on_clicked(button)
		else:
			_launch(["/bin/sh", "-c", on_click])
	return Button(
		child=CenterBox(
			start_children=[
				Label(label=label, h_align="start", name="dropdown-option-label"),
			],
			end_children=[
				Label(label=keybind, h_align="end", name="dropdown-option-keybind")
			],
			orientation="horizontal",
			h_align="fill",
			h_expand=True,
			v_expand=True,
		),
		name="dropdown-option",
		h_align="fill",
		on_clicked=on_click_subthread,
		h_expand=True,
		v_expand=True,
	)

class Dropdown(EnvDropdown):
	"""EnvMenu for envshell"""
	def __init__(self, parent, **kwargs):
		super().__init__(
			dropdown_id="os-menu",
			parent=parent,
			dropdown_children=[
				dropdown_option(self, "Acerca de este PC", on_clicked=lambda b: About().toggle(b)),
				dropdown_divider(""),
				dropdown_option(self, "Preferencias de EnvShell", on_clicked=lambda b: _launch([sys.executable, str(Path(__file__).resolve().parents[2] / "utils/envsettings.py")])),
				dropdown_option(self, "Configuración de Hyprland", on_clicked=lambda b: _launch(["xdg-open", str(Path.home() / ".config/hypr")])),
				dropdown_option(self, "Wiki de CachyOS", on_clicked=lambda b: _launch(["xdg-open", "https://wiki.cachyos.org/"])),
				dropdown_divider(""),
				dropdown_option(self, "Bloquear sesión", keybind="Super + L", on_clicked=lambda b: parent.lock_session()),
				dropdown_option(self, "Energía y sesión…", keybind="Super + Alt + C", on_clicked=lambda b: parent.toggle_session_menu()),
			],
			**kwargs,
		)

class ItemWidget:
	def __init__(self, parent, icon: str, icon_size: int=24, id_: str|None=None, dropdown: list=[]):
		self.icon = icon
		self.id = id_
		self.parent = parent
		options = []
		for i in dropdown:
			if not (i.get("divider") and len(i) == 1):
				options.append(dropdown_option(self, i["label"], i.get("keybind", ""), on_click=i.get("on-clicked", "")))
			if i.get("divider") is not None:
				options.append(dropdown_divider(""))
		self.menu = DropDownMouseCapture(layer="top", child_window=EnvDropdown(
			dropdown_id=self.id,
			parent=self.parent,
			dropdown_children=options,
		))
		self.button = Button(
			image=Svg(icon, size=icon_size),
			style_classes="button",
			on_clicked=lambda b: self.menu.toggle_mousecapture(),
		)
		self.menu.child_window.set_pointing_to(self.button)

	def build(self):
		return self.button

class EnvPanel(Window):
	"""Top Panel for envshell"""
	def __init__(self, **kwargs):
		super().__init__(
			layer="top",
			title="envshell-panel",
			anchor=self.get_pos(),
			exclusivity="auto",
			margin=(0,0,0,0),
			name="env-panel",
			style_classes="",
			style=f"""
				border-radius: {10 if c.get_rule("Panel.mode") == "floating" else 0}px;
				background-color: {"alpha(#202124, 0.32)" if c.get_rule("Panel.transparent") and c.get_rule("General.transparency") else "#222"};
				border-bottom: 1px solid {"alpha(#ffffff, 0.12)" if c.get_rule("Panel.transparent") and c.get_rule("General.transparency") else "#333"};
			""",
			size=(int(c.get_rule("Display.resolution").split("x")[0]), int(c.get_rule("Panel.height"))),
			**kwargs,
		)

		if c.get_rule("Panel.mode") == "floating":
			self.set_property("margin", (5, 5, 5, 5))
		elif c.get_rule("Panel.mode") == "normal":
			self.set_property("margin", (0, 0, 0, 0))

		self.set_property("height-request", c.get_rule("Panel.height"))

		self.hidden = False

		self.envlight = MouseCapture(layer="top", child_window=EnvLight())
		self.session_menu = MouseCapture(layer="top", child_window=SessionMenu())
		self.envlight.child_window.connect("notify::visible", self._dismiss_session_on_launcher)
		self.date_time = Button(
			child=DateTime(formatters=settings_value("Panel.date-format", DATE_DEFAULT), name="date-time"),
			on_clicked=lambda *_: self.toggle_control_page("calendar"),
			style_classes="button"
		)
		self.envsh_button_dropdown = DropDownMouseCapture(layer="top", child_window=Dropdown(parent=self))

		self.control_center = MouseCapture(layer="top", child_window=EnvControlCenter())
		self.control_center_image = Svg(get_relative_path("../../assets/svgs/control-center.svg"), size=16, name="control-center-image")
		self.control_center_button = Button(image=self.control_center_image, name="control-center-button", style_classes="button", on_clicked=lambda *_: self.toggle_control_page("home"))

		logo = Path.home() / "cachyos-logo.svg"
		try:
			logo_path = str(logo) if logo.is_file() else get_relative_path("../../assets/svgs/envshell-mark.svg")
			logo_widget = Svg(svg_file=logo_path, size=18)
		except Exception:
			logo_widget = Label(label="E", name="panel-system-mark")
		self.envsh_button = Button(
			child=logo_widget,
			name="envsh-button",
			style_classes="button",
			tooltip_text="EnvShell",
			on_clicked=lambda b: self.envsh_button_dropdown.toggle_mousecapture()
		)
		self.envsh_button_dropdown.child_window.set_pointing_to(self.envsh_button)
		self.power_button_image = Svg(get_relative_path("../../assets/svgs/battery.svg"), name="control-center-image")
		self.power_button = Button(image=self.power_button_image, name="power-button", style_classes="button")

		self.search_button_image = status_icon("search", name="search-button-image")
		self.search_button = Button(image=self.search_button_image, name="search-button", style_classes="button")
		self.search_button.connect("clicked", self.envlight.toggle_mousecapture)
		notice_box = Gtk.Box(spacing=3)
		notice_icon = Gtk.Image.new_from_icon_name("preferences-system-notifications-symbolic", Gtk.IconSize.BUTTON)
		notice_icon.set_pixel_size(16)
		notice_box.pack_start(notice_icon, False, False, 0)
		self.notice_count = Gtk.Label()
		self.notice_count.get_style_context().add_class("env-notification-count")
		self.notice_count.set_no_show_all(True)
		notice_box.pack_start(self.notice_count, False, False, 0)
		self.notification_button = Button(child=notice_box, name="notification-button", style_classes="button")
		self.notification_button.connect("clicked", lambda *_: notifications.emit("toggle-requested"))
		notice_box.show_all()
		def sync_notifications(*_):
			count = notifications.unread_count
			self.notice_count.set_text(str(count))
			self.notice_count.set_visible(count > 0)
			self.notification_button.set_tooltip_text("Notificaciones" if notifications.owned else "Notificaciones · otro servicio activo")
		notifications.connect("changed", sync_notifications)
		sync_notifications()


		self.wifi_button_image = status_icon("wifi", name="wifi-button-image")
		wlan = envshell_service.sc("wlan-changed", self.wlan_changed)
		self.wifi_button = Button(
			image=self.wifi_button_image,
			name="wifi-button",
			style_classes="button",
			on_clicked=self.toggle_network_menu
		)

		bluetooth = envshell_service.sc("bluetooth-changed", self.bluetooth_changed)
		self.bluetooth_button_image = status_icon("bluetooth", name="bluetooth-button-image")

		self.notch_spot = Box(
			name="notch-spot",
			size=(400, c.get_rule("Panel.height")),
			h_expand=True,
			v_expand=True
		)

		self._use_notch_osd = bool(c.get_rule("Notch.enable"))
		if not self._use_notch_osd:
			self.osd_window_scale = Scale(
				orientation="horizontal",
				name="osd-window-scale",
				h_align="center",
				v_align="center",
				h_expand=True,
				v_expand=True,
				min_value=0,
				max_value=100,
				style=styler({
					"#osd-window-scale": style_dict(
						margin_left=px(20),
					),
					"#osd-window-scale slider": style_dict(
						background_image="none",
						background_color=colors.transparent,
						padding=px(2),
						border_radius=px(20),
					),
					"#osd-window-scale .small slider": style_dict(
						background_image="none",
						background_color=colors.transparent,
						padding=px(0),
					),
					"#osd-window-scale scale": style_dict(
						background_color=colors.transparent,
						margin_top=px(10),
						border_radius=px(20),
					),
					"#osd-window-scale trough": style_dict(
						min_width=px(25),
						border_radius=px(99),
						background_color=alpha("#666", 0.5),
						border=px(1) + "solid" + alpha("#444", 0.3),
					),
					"#osd-window-scale highlight": style_dict(
						background=alpha(colors.white, 0.8),
						border_radius=px(99),
					),
					"#osd-window-scale mark indicator": style_dict(
						background="none",
						background_image="none",
						color=alpha(colors.white, 0.2),
					),
					"#osd-window-scale mark label": style_dict(
						background="none",
						background_image="none",
						color=alpha(colors.white, 0.2),
					),
				}),
				increments=(1, 1),
				marks=[ScaleMark(x, position="bottom", markup=str(x) if x % 20 == 0 else "") for x in range(10, 96, 10)],
				size=(230, 16),
			)

			try:
				self.osd_window_muted = bool(audio_service.speaker.muted) if audio_service.speaker else False
			except Exception:
				self.osd_window_muted = False

			self.osd_window_image = Svg(get_relative_path("../../assets/svgs/audio-volume.svg"), size=(64, 250), name="osd-image", h_align="center", v_align="center", h_expand=True, v_expand=True)

			self.osd_window = OsdWindow(
				_children=[
					self.osd_window_image,
					self.osd_window_scale
				],
				margin=(0, 0, 120, 0),
	            anchor="center bottom",
	            visible=False,
	            all_visible=False,
				name="osd-window",
				h_expand=True,
				v_expand=True,
				h_align="center",
				v_align="center",
			)

		self._speaker_osd_state = None
		try:
			if audio_service.speaker:
				self._speaker_osd_state = (round(float(audio_service.speaker.volume)),
					bool(audio_service.speaker.muted))
		except Exception:
			pass

		def update_osd_window(aservice):
			def sync():
				try:
					speaker = aservice.speaker
					if not speaker:
						self._speaker_osd_state = None
						return False
					volume, muted = round(float(speaker.volume)), bool(speaker.muted)
				except Exception:
					return False
				state, previous = (volume, muted), self._speaker_osd_state
				self._speaker_osd_state = state
				if previous is None or state == previous:
					return False
				if self._use_notch_osd:
					notch_osd.publish("volume", volume, muted)
				else:
					audio_level = 0 if muted else max(0, min(int(math.ceil(volume/33)), 3))
					self.osd_window_scale.set_value(max(0, min(volume, 100)))
					self.osd_window_image.set_from_file(get_relative_path(f"../../assets/svgs/volume/audio-volume-{audio_level}.svg"))
					self.osd_window_muted = muted
					self.osd_window.show()
				return False
			GLib.idle_add(sync)

		audio_service.connect("changed", update_osd_window)

		if not self._use_notch_osd:
			self.osd_window.set_property("width-request", 250)
			self.osd_window.set_property("height-request", 250)


		self.global_menu_file   = None
		self.global_menu_edit   = None
		self.global_menu_view   = DropDownMouseCapture(layer="top", child_window=EnvDropdown(
			dropdown_id="global-menu-view",
			parent=self,
			dropdown_children=[
				dropdown_option(self, "Pantalla completa", on_clicked=lambda b: _window_action('hl.dsp.window.fullscreen({ mode = "fullscreen" })')),
			]
		))
		self.global_menu_go     = None
		self.global_menu_window = DropDownMouseCapture(layer="top", child_window=EnvDropdown(
			dropdown_id="global-menu-window",
			parent=self,
			dropdown_children=[
				dropdown_option(self, "Maximizar / restaurar", on_clicked=lambda b: _window_action('hl.dsp.window.fullscreen({ mode = "maximized" })')),
				dropdown_option(self, "Mover a la izquierda", on_clicked=lambda b: _window_action('hl.dsp.window.move({ direction = "l" })')),
				dropdown_option(self, "Mover a la derecha", on_clicked=lambda b: _window_action('hl.dsp.window.move({ direction = "r" })')),
				dropdown_option(self, "Siguiente ventana", on_clicked=lambda b: _window_action("hl.dsp.window.cycle_next()")),
				dropdown_divider(""),
				dropdown_option(self, "Flotante / mosaico", on_clicked=lambda b: _window_action('hl.dsp.window.float({ action = "toggle" })')),
				dropdown_option(self, "Centrar", on_clicked=lambda b: _window_action("hl.dsp.window.center()")),
				dropdown_option(self, "Agrupar", on_clicked=lambda b: _window_action("hl.dsp.group.toggle()")),
				dropdown_option(self, "Fijar ventana", on_clicked=lambda b: _window_action("hl.dsp.window.pin()")),
				dropdown_divider(""),
				dropdown_option(self, "Cerrar ventana", on_clicked=lambda b: _window_action("hl.dsp.window.close()")),
			]
		))

		self.global_menu_help   = DropDownMouseCapture(layer="top", child_window=EnvDropdown(
			dropdown_id="global-menu-help",
			parent=self,
			dropdown_children=[
				dropdown_option(self, "envShell", on_clicked=lambda b: _launch(["xdg-open", "https://github.com/E3nviction/envshell"])),
				dropdown_divider("---------------------"),
				dropdown_option(self, "Documentación de CachyOS", on_clicked=lambda b: _launch(["xdg-open", "https://wiki.cachyos.org/"])),
			]
		))
		self.bluetooth_menu = DropDownMouseCapture(layer="top", child_window=EnvDropdown(
			dropdown_id="bluetooth-menu",
			parent=self,
			dropdown_children=[
				dropdown_option(self, "Toggle Bluetooth", on_clicked=lambda b: exec_shell_command_async(f"bluetoothctl power {'off' if envshell_service.bluetooth == 'On' else 'on'}")),
			]
		))

		self.global_menu_button_title = Button(
			child=ActiveWindow(formatter=FormattedString("{ format_window('None', 'None') if win_title == '' and win_class == '' else format_window(win_title, win_class) }", format_window=self.format_window)),
			name="global-title-button",
			tooltip_text="Acciones de ventana",
			style_classes="button",
			on_clicked=self.show_window_menu,
		)

		self.global_menu_button_file   = Button(label="File",   name="global-menu-button-file",   style_classes="button")
		self.global_menu_button_edit   = Button(label="Edit",   name="global-menu-button-edit",   style_classes="button")
		self.global_menu_button_view   = Button(label="Vista",   name="global-menu-button-view",   style_classes="button", on_clicked=lambda b: self.global_menu_view.toggle_mousecapture())
		self.global_menu_view.child_window.set_pointing_to(self.global_menu_button_view)
		self.global_menu_button_go     = Button(label="Go",     name="global-menu-button-go",     style_classes="button")
		self.global_menu_button_window = Button(label="Ventana", name="global-menu-button-window", style_classes="button", on_clicked=self.show_window_menu)
		self.global_menu_window.child_window.set_pointing_to(self.global_menu_button_window)
		self.global_menu_button_help   = Button(label="Ayuda",   name="global-menu-button-help",   style_classes="button", on_clicked=lambda b: self.global_menu_help.toggle_mousecapture())
		self.global_menu_help.child_window.set_pointing_to(self.global_menu_button_help)
		self.bluetooth_button = Button(
			image=self.bluetooth_button_image,
			name="bluetooth-button",
			style_classes="button",
			on_clicked=self.toggle_bluetooth_menu
		)
		self.bluetooth_menu.child_window.set_pointing_to(self.bluetooth_button)

		self.systray = None
		self.systray_button = None
		if c.get_rule("Panel.Widgets.system-tray.enable"):
			# Both views share one existing watcher and one refresh worker.
			expandable = bool(c.get_rule("Panel.Widgets.system-tray.expandable"))
			self.tray_view = TrayView()
			self.control_center.child_window.set_tray_view(self.tray_view)
			self.systray = self.tray_view.make_strip(limit=6 if expandable else 40)
			if expandable:
				self.systray_button = Button(
					label="‹",
					name="systray-button",
					style_classes="button",
					tooltip_text="Aplicaciones en la bandeja",
					on_clicked=lambda *_: self.toggle_control_page("tray"),
				)

		envshell_service.connect("current-dropdown-changed", self.changed_dropdown)
		envshell_service.connect("dropdowns-hide-changed", self.hide_dropdowns)

		left_widgets = []

		if c.get_rule("Panel.Widgets.info-menu.enable"): left_widgets.append(self.envsh_button)
		if c.get_rule("Panel.Widgets.global-title.enable"): left_widgets.append(self.global_menu_button_title)
		if c.get_rule("Panel.Widgets.global-menu.enable"):
			left_widgets.extend([
				self.global_menu_button_view,
				self.global_menu_button_window,
				self.global_menu_button_help,
			])

		right_widgets = []

		if self.systray is not None: right_widgets.append(self.systray)
		if self.systray_button is not None: right_widgets.append(self.systray_button)
		if c.get_rule("Panel.Widgets.battery.enable") and _has_battery(): right_widgets.append(self.power_button)
		if c.get_rule("Panel.Widgets.wifi.enable"): right_widgets.append(self.wifi_button)
		if c.get_rule("Panel.Widgets.bluetooth.enable"): right_widgets.append(self.bluetooth_button)
		if c.get_rule("Panel.Widgets.search.enable"): right_widgets.append(self.search_button)
		if c.get_rule("Notifications.enable"): right_widgets.append(self.notification_button)
		if c.get_rule("Panel.Widgets.control-center.enable"): right_widgets.append(self.control_center_button)
		if c.get_rule("Panel.Widgets.date.enable"): right_widgets.append(self.date_time)
		if c.get_rule("Mods") is not None:
			mods = c.get_rule("Mods")

			for mod in mods:
				right_widgets.insert(0, ItemWidget(self, mods[mod]["icon"], mods[mod].get("icon-size", 24), mod, mods[mod]["options"]).build())

		self.children = CenterBox(
			h_expand=True,
			h_align="fill",
			start_children=left_widgets if c.get_rule("Panel.Widgets.left.enable") else [],
			center_children=[self.notch_spot],
			end_children=right_widgets if c.get_rule("Panel.Widgets.right.enable") else [],
		)

		self.conn = get_hyprland_connection()

		GLib.timeout_add(100, self.poll_mouse)

	def poll_mouse(self):
		# With the panel permanently visible, do not issue compositor IPC queries.
		if not c.get_rule("Panel.autohide") or not self.conn.ready:
			return True
		try:
			self.cursor_pos = [int(x) for x in self.conn.send_command("/cursorpos").reply.split(b", ")]
			if len(self.cursor_pos) == 2:
				self.toggle_panel()
		except (AttributeError, OSError, ValueError):
			pass
		return True

	def show_window_menu(self, button):
		self.global_menu_window.child_window.set_pointing_to(button)
		self.global_menu_window.toggle_mousecapture()

	def toggle_bluetooth_menu(self, *_):
		self.toggle_control_page("bluetooth")

	def toggle_panel(self, show=None):
		if not c.get_rule("Panel.autohide") == True: return
		if self.hidden:
			if self.cursor_pos[1] < 2: self.hidden = False
		else:
			if self.cursor_pos[1] > self.get_allocation().height + 10: self.hidden = True
		if self.hidden:
			if c.get_rule("Panel.mode") == "floating": idle_add(self.set_property, "margin", (-(self.get_allocation().height - 1),5,5,5))
			elif c.get_rule("Panel.mode") == "normal": idle_add(self.set_property, "margin", (-(self.get_allocation().height - 1),0,0,0))
		else:
			if c.get_rule("Panel.mode") == "floating": idle_add(self.set_property, "margin", (5,5,5,5))
			elif c.get_rule("Panel.mode") == "normal": idle_add(self.set_property, "margin", (0,0,0,0))

	def toggle_network_menu(self, *_):
		self.toggle_control_page("network")

	def wlan_changed(self, _, wlan):
		update_status_icon(self.wifi_button_image, "wifi", wlan != "No Connection")
	def bluetooth_changed(self, _, bluetooth):
		update_status_icon(self.bluetooth_button_image, "bluetooth", bluetooth == "On")

	def hide_dropdowns(self, _, value):
		self.envsh_button.remove_style_class("active")
		self.global_menu_button_edit.remove_style_class("active")
		self.global_menu_button_file.remove_style_class("active")
		self.global_menu_button_go.remove_style_class("active")
		self.global_menu_button_help.remove_style_class("active")
		self.global_menu_button_title.remove_style_class("active")
		self.global_menu_button_view.remove_style_class("active")
		self.global_menu_button_window.remove_style_class("active")

	def changed_dropdown(self, _, dropdown_id):
		self.hide_dropdowns(_, True)
		match dropdown_id:
			case "os-menu": self.envsh_button.add_style_class("active")
			case "global-menu-edit": self.global_menu_button_edit.add_style_class("active")
			case "global-menu-file": self.global_menu_button_file.add_style_class("active")
			case "global-menu-go": self.global_menu_button_go.add_style_class("active")
			case "global-menu-help": self.global_menu_button_help.add_style_class("active")
			case "global-menu-title": self.global_menu_button_title.add_style_class("active")
			case "global-menu-view": self.global_menu_button_view.add_style_class("active")
			case "global-menu-window": self.global_menu_button_window.add_style_class("active")
			case _: pass

	def _dismiss_session_on_launcher(self, widget, *_):
		if widget.is_visible() and self.session_menu.is_visible():
			self.session_menu.toggle_mousecapture()

	def _close_session_peers(self):
		for popup in (self.envsh_button_dropdown, self.envlight, self.control_center):
			if popup.is_visible():
				popup.toggle_mousecapture()

	def lock_session(self):
		self._close_session_peers()
		if self.session_menu.is_visible():
			self.session_menu.toggle_mousecapture()
		try:
			process = launch_session("lock")
			threading.Thread(target=process.wait, daemon=True).start()
		except (OSError, ValueError) as exc:
			logger.warning(f"[Session] {exc}")

	def toggle_session_menu(self):
		self._close_session_peers()
		self.session_menu.toggle_mousecapture()

	def toggle_control_page(self, page):
		if self.session_menu.is_visible():
			self.session_menu.toggle_mousecapture()
		capture = self.control_center
		center = capture.child_window
		if capture.is_visible() and center._page == page:
			capture.toggle_mousecapture()
			return
		center.open_page(page)
		if not capture.is_visible():
			capture.toggle_mousecapture()


	def get_pos(self):
		full = c.get_rule("Panel.full")
		return "top left right center" if full else "top center"

	def format_window(self, title, wmclass):
		name = app_name_class.format_app_name(title, wmclass, True)
		if c.is_window_autohide(wmclass=name, title=name):
			self.add_style_class("empty")
		else:
			self.remove_style_class("empty")
		return name
