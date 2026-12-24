# Modified for the independent Rafruwu EnvShell adaptation (2026). See repository NOTICE and CREDITS.md; original notices retained.
"""EnvShell desktop controls, with the original network/Bluetooth backends."""
import json
import math
import os
import re
import shutil
import subprocess
import threading
import time
from loguru import logger

from fabric.widgets.wayland import WaylandWindow as Window
import gi
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import GLib, Gtk, Pango, GtkLayerShell

from utils.roam import envshell_service, audio_service
from utils.envgame_bus import game_state
from utils.envgame_view import GameView
from utils.desktop_quick import DesktopQuick
from utils.perf_wake import WakeBus
from utils.app_scope import spawn_scoped
from utils.wifi_backend import fetch_currently_connected_ssid
from widgets.wifi import WifiMenu
from .bluetooth import BluetoohConnections
from widgets.panel_extras import CalendarView
from .device_controls import AudioDevicesView, BrightnessControl


def _style(widget, *classes):
    context = widget.get_style_context()
    for name in classes:
        context.add_class(name)
    return widget


def _label(text, style=None, max_chars=None):
    widget = Gtk.Label(label=text, xalign=0)
    if style:
        _style(widget, style)
    if max_chars is not None:
        widget.set_ellipsize(Pango.EllipsizeMode.END)
        widget.set_max_width_chars(max_chars)
        widget.set_single_line_mode(True)
    return widget


def _box(vertical=False, spacing=0, homogeneous=False):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
                   spacing=spacing, homogeneous=homogeneous)


def _image(name, size=19):
    image = Gtk.Image.new_from_icon_name(name, Gtk.IconSize.BUTTON)
    image.set_pixel_size(size)
    image.show()
    return image


def _icon_button(icon, tooltip, callback):
    button = Gtk.Button()
    button.set_image(_image(icon))
    button.set_always_show_image(True)
    button.set_tooltip_text(tooltip)
    button.connect("clicked", callback)
    return _style(button, "cc-icon-button")


def _tile(icon, title, status, action):
    button = _style(Gtk.Button(), "cc-tile")
    row = _box(spacing=7)
    image = _style(_image(icon, 17), "cc-tile-icon")
    column = _box(vertical=True, spacing=3)
    column.pack_start(_label(title, "cc-title"), False, False, 0)
    subtitle = _label(status, "cc-muted", 15)
    column.pack_start(subtitle, False, False, 0)
    row.pack_start(image, False, False, 0)
    row.pack_start(column, True, True, 0)
    button.add(row)
    button.connect("clicked", action)
    return button, image, subtitle


def _state(widget, active):
    ctx = widget.get_style_context()
    if active:
        ctx.add_class("cc-on")
    else:
        ctx.remove_class("cc-on")


def _read_command(args):
    """Read status with a short timeout; never prompt, escalate, or use a shell."""
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=2,
                                env={**os.environ, "LC_ALL": "C"}, check=False)
        return result.stdout if result.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _bluetooth_status():
    output = _read_command(["bluetoothctl", "show"])
    match = re.search(r"^\s*Powered:\s*(yes|no)\s*$", output, re.M)
    return "On" if match and match[1] == "yes" else "Off" if match else "Unavailable"


def _display_status():
    try:
        monitors = json.loads(_read_command(["hyprctl", "-j", "monitors"]))
        monitors = [m for m in monitors if not m.get("disabled", False)]
        if not monitors:
            return "Pantalla", "Sin información"
        monitor = next((m for m in monitors if m.get("focused")), monitors[0])
        name = monitor.get("model") or monitor.get("name") or "Pantalla"
        width, height = int(monitor["width"]), int(monitor["height"])
        refresh = round(float(monitor["refreshRate"]))
        return str(name), f"{width} × {height} · {refresh} Hz"
    except (ValueError, TypeError, KeyError, AttributeError):
        return "Pantalla", "Sin información"


def _stream(kind):
    try:
        return getattr(audio_service, kind, None)
    except Exception:
        return None


def _volume(stream):
    if stream is None:
        return None
    try:
        value = float(stream.volume)
        return round(value) if math.isfinite(value) else None
    except Exception:
        return None


def _muted(stream):
    if stream is None:
        return None
    try:
        return bool(stream.muted)
    except Exception:
        return None


def _description(stream):
    try:
        return str(stream.description or stream.name or "Salida predeterminada")
    except Exception:
        return "Salida predeterminada"


class EnvControlCenter(Window):
    def __init__(self, **kwargs):
        super().__init__(
            layer="top", title="envshell", anchor="right top",
            margin="8px 12px 0px 0px", exclusivity="none",
            keyboard_mode="on-demand", name="control-center-menu", visible=False,
            **kwargs,
        )
        GtkLayerShell.set_namespace(self, "envshell-control-center")
        self.has_bluetooth_open = False
        self.has_wifi_open = False
        self._page = "home"
        self._syncing_audio = False
        self._audio_queued = False
        self._status_bus = WakeBus("status")
        self._stop = self._status_bus.stop
        self._status_visible = threading.Event()
        self.add_keybinding("Escape", self.hide_controlcenter)

        self.wifi_man = WifiMenu()
        self.bluetooth_man = None
        self._bluetooth_failed = False

        # Retain the Wi-Fi/Ethernet glyph chosen by the user in the panel.
        self.wlan_widget, self.wlan_icon, self.wlan_label = _tile(
            "network-wireless-signal-excellent-symbolic", "Internet", "Conectando…", self.open_wifi)
        self.bluetooth_widget, self.bluetooth_icon, self.bluetooth_label = _tile(
            "bluetooth-symbolic", "Bluetooth", "Consultando…", self.open_bluetooth)
        self.focus_widget, self.focus_icon, self.focus_label = _tile(
            "weather-clear-night-symbolic", "No molestar", "Desactivado", self.set_dont_disturb)
        self.microphone_widget, self.microphone_icon, self.microphone_label = _tile(
            "audio-input-microphone-symbolic", "Micrófono", "Consultando…", self.toggle_microphone)

        # Compact grouped controls, retaining the EnvShell layout principle
        # without coloring entire tiles. Click outside or Escape to close.
        connectivity = _style(_box(vertical=True, spacing=1), "cc-group")
        connectivity.pack_start(self.wlan_widget, True, True, 0)
        connectivity.pack_start(self.bluetooth_widget, True, True, 0)
        quick_controls = _style(_box(vertical=True, spacing=1), "cc-group")
        quick_controls.pack_start(self.focus_widget, True, True, 0)
        quick_controls.pack_start(self.microphone_widget, True, True, 0)
        quick_row = _box(spacing=7, homogeneous=True)
        quick_row.pack_start(connectivity, True, True, 0)
        quick_row.pack_start(quick_controls, True, True, 0)

        self.volume_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.volume_scale.set_draw_value(False)
        self.volume_scale.set_hexpand(True)
        self.volume_scale.connect("value-changed", self.set_volume)
        self.volume_scale.set_sensitive(False)
        self.volume_value = _label("—", "cc-value")
        self.output_label = _label("Sin salida", "cc-muted", 36)
        self.speaker_button = _icon_button("audio-volume-high-symbolic", "Silenciar salida", self.toggle_speaker)
        self.speaker_button.set_sensitive(False)
        audio_header = _box(spacing=8)
        audio_header.pack_start(_label("Sonido", "cc-title"), True, True, 0)
        if shutil.which("pavucontrol"):
            audio_header.pack_end(_icon_button("emblem-system-symbolic", "Ajustes de audio",
                                               self.open_audio_settings), False, False, 0)
        audio_header.pack_end(self.volume_value, False, False, 0)
        audio_controls = _box(spacing=8)
        audio_controls.pack_start(self.speaker_button, False, False, 0)
        audio_controls.pack_start(self.volume_scale, True, True, 0)
        audio_card = _style(_box(vertical=True, spacing=7), "cc-card")
        audio_card.pack_start(audio_header, False, False, 0)
        self.audio_device_button = _style(Gtk.Button(), "cc-device-link")
        device_row = _box(spacing=5)
        device_row.pack_start(self.output_label, True, True, 0)
        device_row.pack_end(_image("go-next-symbolic", 15), False, False, 0)
        self.audio_device_button.add(device_row)
        self.audio_device_button.set_tooltip_text("Elegir dispositivos de entrada y salida")
        self.audio_device_button.connect("clicked", self.open_audio_devices)
        audio_card.pack_start(self.audio_device_button, False, False, 0)
        audio_card.pack_start(audio_controls, False, False, 0)
        self.display_model = _label("Pantalla", "cc-title", 30)
        self.display_mode = _label("Consultando…", "cc-muted", 30)
        display_info = _box(vertical=True, spacing=4)
        display_info.pack_start(self.display_model, False, False, 0)
        display_info.pack_start(self.display_mode, False, False, 0)
        display_card = _style(_box(vertical=True, spacing=8), "cc-card")
        display_header = _box(spacing=10)
        display_header.pack_start(_image("video-display-symbolic", 24), False, False, 0)
        display_header.pack_start(display_info, True, True, 0)
        display_card.pack_start(display_header, False, False, 0)
        self.brightness = BrightnessControl()
        display_card.pack_start(self.brightness, False, False, 0)

        self.desktop_quick = DesktopQuick(self, _tile, _style, _box, _state)
        self.game_view = GameView(self)
        self.game_box = self._surface(self.game_view.detail)
        self.center_box = self._surface(quick_row, display_card, audio_card, self.desktop_quick.widget, self.game_view.home)
        back = _style(Gtk.Button(label="‹  Volver a controles"), "cc-text-button")
        back.connect("clicked", self.close_wifi)
        self.wifi_center_box = self._surface(back, self.wifi_man)
        # Do not start Fabric's bluetoothctl client until a controller is available
        # and the user opens this view. A system without Bluetooth needs no client.
        bluetooth_back = _style(Gtk.Button(label="‹  Volver a controles"), "cc-text-button")
        bluetooth_back.connect("clicked", self.close_bluetooth)
        self._bluetooth_message = _label("Buscando adaptador…", "cc-muted", 32)
        self.bluetooth_center_box = self._surface(bluetooth_back, self._bluetooth_message)
        self.audio_devices = AudioDevicesView(self.volume_changed)
        audio_back = _style(Gtk.Button(label="‹  Volver a controles"), "cc-text-button")
        audio_back.connect("clicked", self.close_audio_devices)
        self.audio_devices_box = self._surface(audio_back, self.audio_devices)
        self.calendar_view = CalendarView()
        self.calendar_box = self._surface(self.calendar_view)
        self.tray_view = None
        self.tray_box = None
        self._show_page("home")

        envshell_service.connect("dont-disturb-changed", self._sync_focus)
        game_handler=game_state.connect("changed", self._sync_focus)
        self.connect("destroy",lambda *_:game_state.disconnect(game_handler))
        envshell_service.connect("wlan-changed", self.wlan_changed)
        envshell_service.connect("bluetooth-changed", self.bluetooth_changed)
        audio_service.connect("changed", self.volume_changed)
        self._sync_focus()
        self._sync_audio()
        self.connect("destroy", lambda *_: self._status_bus.close())
        threading.Thread(target=self._status_worker, daemon=True).start()

    def _surface(self, *widgets):
        box = _style(_box(vertical=True, spacing=8), "cc-surface")
        box.set_name("control-center-widgets")
        box.set_size_request(310, -1)
        for widget in widgets:
            box.pack_start(widget, False, False, 0)
        return box

    def _show_page(self, page):
        if self.tray_view is not None and self._page == "tray" and page != "tray":
            self.tray_view.stop()
        if self._page == "audio" and page != "audio":
            self.audio_devices.stop()
        self._page = page
        self.has_wifi_open = page == "network"
        self.has_bluetooth_open = page == "bluetooth"
        widget = {"home": self.center_box, "network": self.wifi_center_box,
                  "bluetooth": self.bluetooth_center_box,
                  "calendar": self.calendar_box,
                  "audio": self.audio_devices_box,
                  "game": self.game_box,
                  "tray": self.tray_box}[page]
        self.children = widget
        widget.show_all()
        self._set_scan(self.has_bluetooth_open)
        if self.is_visible():
            self._start_current_view()

    def _start_current_view(self):
        if self._page == "home":
            self.brightness.refresh()
            self.desktop_quick.refresh()
        elif self._page == "audio":
            self.audio_devices.start()
        elif self._page == "tray" and self.tray_view is not None:
            self.tray_view.start()

    def open_audio_devices(self, *_):
        self._show_page("audio")

    def close_audio_devices(self, *_):
        self._show_page("home")

    def set_tray_view(self, view):
        self.tray_view = view
        self.tray_box = self._surface(view)

    def open_page(self, page):
        if page == "network":
            self.open_wifi()
        elif page == "bluetooth":
            self.open_bluetooth()
        elif page == "audio":
            self.open_audio_devices()
        elif page == "calendar":
            self.calendar_view.reset()
            self._show_page("calendar")
        elif page == "tray":
            if self.tray_box is not None:
                self._show_page("tray")
        else:
            self._show_page("home")

    def _set_scan(self, enabled):
        if self.bluetooth_man is None:
            return
        try:
            client = self.bluetooth_man.client
            enabled = bool(enabled and client.enabled)
            if client.scanning != enabled:
                client.scanning = enabled
        except Exception:
            # No controller: the menu still opens and remains usable for other controls.
            pass

    def open_wifi(self, *_):
        self._show_page("network")

    def close_wifi(self, *_):
        self._show_page("home")

    def _prepare_bluetooth(self, state):
        if self.bluetooth_man is not None:
            return
        if state not in ("On", "Off"):
            self._bluetooth_message.set_text("No hay adaptador Bluetooth disponible" if state == "Unavailable" else "Buscando adaptador…")
            return
        if self._bluetooth_failed:
            self._bluetooth_message.set_text("No se pudo iniciar Bluetooth. Volvé a abrir.")
            return
        try:
            widget = BluetoohConnections(self)
        except Exception as exc:
            self._bluetooth_failed = True
            self._bluetooth_message.set_text("No se pudo iniciar Bluetooth. Volvé a abrir.")
            logger.warning(f"[Bluetooth] {type(exc).__name__}")
            return
        self.bluetooth_man = widget
        for child in self.bluetooth_center_box.get_children():
            self.bluetooth_center_box.remove(child)
        self.bluetooth_center_box.pack_start(widget, False, False, 0)
        self.bluetooth_center_box.show_all()

    def open_bluetooth(self, *_):
        self._bluetooth_failed = False
        self._prepare_bluetooth(envshell_service.bluetooth)
        self._show_page("bluetooth")
        self._status_bus.wake.set()

    def close_bluetooth(self, *_):
        self._show_page("home")

    def _init_mousecapture(self, mousecapture):
        self._mousecapture_parent = mousecapture

    def _set_mousecapture(self, visible):
        if not visible:
            self._status_visible.clear()
            self.set_visible(False)
            self._show_page("home")
        else:
            self._status_visible.set()
            self._status_bus.wake.set()
            self._sync_audio()
            self.set_visible(True)
            self._start_current_view()

    def hide_controlcenter(self, *_):
        parent = getattr(self, "_mousecapture_parent", None)
        if parent is not None and parent.is_visible():
            parent.toggle_mousecapture()
        else:
            self._set_mousecapture(False)

    def _sync_focus(self, *_):
        active = bool(envshell_service.dont_disturb)
        self.focus_label.set_text("Activado" if active else "EnvGame · temporal" if game_state.quiet else "Desactivado")
        self.focus_widget.set_tooltip_text("Cambia No molestar manual; EnvGame es temporal.")
        _state(self.focus_widget, active or game_state.quiet)

    def set_dont_disturb(self, *_):
        envshell_service.dont_disturb = not bool(envshell_service.dont_disturb)
        self._sync_focus()

    def set_volume(self, scale, *_):
        if self._syncing_audio:
            return
        stream = _stream("speaker")
        if stream is None:
            return
        try:
            stream.volume = round(scale.get_value())
        except Exception as exc:
            logger.warning(f"[Control center] No se pudo ajustar el volumen: {exc}")
        self.volume_changed()

    def toggle_speaker(self, *_):
        self._toggle_mute("speaker")

    def toggle_microphone(self, *_):
        self._toggle_mute("microphone")

    def _toggle_mute(self, kind):
        stream = _stream(kind)
        muted = _muted(stream)
        if stream is None or muted is None:
            return
        try:
            stream.muted = not muted
        except Exception as exc:
            logger.warning(f"[Control center] No se pudo cambiar el silencio: {exc}")
        self.volume_changed()

    def volume_changed(self, *_):
        if not self._audio_queued:
            self._audio_queued = True
            GLib.idle_add(self._sync_audio)

    def _sync_audio(self):
        self._audio_queued = False
        self._syncing_audio = True
        try:
            speaker, microphone = _stream("speaker"), _stream("microphone")
            volume, muted = _volume(speaker), _muted(speaker)
            self.volume_scale.set_sensitive(volume is not None)
            self.speaker_button.set_sensitive(muted is not None)
            if volume is not None:
                self.volume_scale.set_value(max(0, min(volume, 100)))
            self.volume_value.set_text("—" if volume is None else "Silencio" if muted else f"{volume}%")
            self.output_label.set_text("Sin salida" if speaker is None else _description(speaker))
            self.output_label.set_tooltip_text(self.output_label.get_text())
            icon = ("audio-volume-muted-symbolic" if muted or volume == 0 else
                    "audio-volume-low-symbolic" if volume is not None and volume < 34 else
                    "audio-volume-medium-symbolic" if volume is not None and volume < 67 else
                    "audio-volume-high-symbolic")
            self.speaker_button.set_image(_image(icon))
            self.speaker_button.set_tooltip_text("Activar sonido" if muted else "Silenciar salida")
            _state(self.speaker_button, muted is True)
            mic_muted = _muted(microphone)
            self.microphone_widget.set_sensitive(mic_muted is not None)
            self.microphone_label.set_text("No disponible" if mic_muted is None else
                                           "Silenciado" if mic_muted else "Sin silenciar")
            self.microphone_icon.set_from_icon_name(
                "microphone-sensitivity-muted-symbolic" if mic_muted else "audio-input-microphone-symbolic",
                Gtk.IconSize.BUTTON)
            self.microphone_icon.set_pixel_size(17)
            _state(self.microphone_widget, mic_muted is True)
        finally:
            self._syncing_audio = False
        return False

    def open_audio_settings(self, *_):
        self.hide_controlcenter()
        try:
            spawn_scoped(["pavucontrol"])
        except (OSError, ValueError) as exc:
            logger.warning(f"[Control center] {exc}")

    def wlan_changed(self, _, wlan):
        connected = bool(wlan and wlan != "No Connection")
        self.wlan_label.set_text(str(wlan) if connected else "Sin conexión")
        self.wlan_label.set_tooltip_text(self.wlan_label.get_text())
        _state(self.wlan_widget, connected)

    def bluetooth_changed(self, _, bluetooth):
        self.bluetooth_label.set_text({"On": "Activado", "Off": "Apagado"}.get(bluetooth, "No disponible"))
        _state(self.bluetooth_widget, bluetooth == "On")
        if self.has_bluetooth_open:
            self._prepare_bluetooth(bluetooth)
            self._set_scan(bluetooth == "On")

    def _apply_status(self, wlan, bluetooth, display):
        if self._stop.is_set():
            return False
        envshell_service.wlan = wlan or "No Connection"
        envshell_service.bluetooth = bluetooth
        if display:
            model, mode = display
            self.display_model.set_text(model)
            self.display_model.set_tooltip_text(model)
            self.display_mode.set_text(mode)
        return False

    def _status_worker(self):
        # Read status on filtered NetworkManager/BlueZ signals, or periodically
        # as a fallback. Keep the original 2 s cadence when the menu is visible.
        last_status = None
        last_display = None
        last_display_at = -1e9
        was_visible = False
        while not self._stop.is_set():
            started = time.monotonic()
            self._status_bus.wake.clear()
            visible = self._status_visible.is_set()
            try:
                wlan = fetch_currently_connected_ssid()
                bluetooth = _bluetooth_status()
                display = None
                if started - last_display_at >= 16 or (visible and not was_visible):
                    display = _display_status()
                    last_display_at = time.monotonic()
                display_changed = display is not None and display != last_display
                if (wlan, bluetooth) != last_status or display_changed:
                    GLib.idle_add(self._apply_status, wlan, bluetooth, display if display_changed else None)
                    last_status = (wlan, bluetooth)
                    if display_changed:
                        last_display = display
            except Exception as exc:
                logger.warning(f"[Control center] Lectura de estado: {exc}")
            was_visible = visible
            delay = 2.0 if visible or not self._status_bus.ready else 6.0
            self._status_bus.wait(delay, started, minimum=.65)
