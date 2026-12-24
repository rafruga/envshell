"""Session-local, allowlisted shortcut actions for EnvShell's existing panel."""
import subprocess
import threading
from gi.repository import Gio, GLib
from loguru import logger
from utils.screenshots import ScreenshotService
from utils.desktop_capture import RecordingService
from utils.envgame_bus import GameController
from utils.wallpaper_schedule import WallpaperSchedule

NAME = "org.envshell.Panel"
PATH = "/org/envshell/Panel"
METHODS = ("ToggleControlCenter", "ToggleNotifications", "BrightnessUp",
           "BrightnessDown", "MediaPlayPause", "MediaNext", "MediaPrevious",
           "ToggleClipboard", "ScreenshotRegion", "ScreenshotFullscreen",
           "StartRecording", "StopRecording", "ToggleRecording",
           "ToggleWindows", "CycleWindows", "CycleWindowsBack", "ConfirmWindows", "CancelWindows", "ToggleWallpapers", "ToggleEmojis", "ToggleSession")
XML = '<node><interface name="' + NAME + '">' + ''.join(
    '<method name="' + name + '"/>' for name in METHODS) + '</interface></node>'


class PanelIPC:
    def __init__(self, panel, notification_center, notch):
        self.panel = panel
        self.notifications = notification_center
        self.notch = notch
        self.screenshots = ScreenshotService()
        self.recording = RecordingService()
        self.game = GameController()
        self.wallpaper_schedule = WallpaperSchedule(panel.envlight.child_window._wallpapers)
        self._bus = None
        self._registration = 0
        self._owner = 0
        self._owned = False
        self._stopped = False
        self._node = Gio.DBusNodeInfo.new_for_xml(XML)
        self._actions = {
            "ToggleControlCenter": self.toggle_control_center,
            "ToggleNotifications": self.toggle_notifications,
            "BrightnessUp": lambda: self.adjust_brightness(5),
            "BrightnessDown": lambda: self.adjust_brightness(-5),
            "MediaPlayPause": lambda: self.media("play-pause"),
            "MediaNext": lambda: self.media("next"),
            "MediaPrevious": lambda: self.media("previous"),
            "ToggleClipboard": self.toggle_clipboard,
            "ScreenshotRegion": lambda: self.screenshot(True),
            "ScreenshotFullscreen": lambda: self.screenshot(False),
            "StartRecording": self.start_recording,
            "StopRecording": self.recording.stop_recording,
            "ToggleRecording": self.toggle_recording,
            "ToggleWindows": lambda: self.toggle_picker("windows"),
            "CycleWindows": lambda: self.cycle_windows(1),
            "CycleWindowsBack": lambda: self.cycle_windows(-1),
            "ConfirmWindows": lambda: self.panel.envlight.child_window.window_switcher.confirm(hold_only=True),
            "CancelWindows": lambda: self.panel.envlight.child_window.window_switcher.cancel(),
            "ToggleWallpapers": lambda: self.toggle_picker("wallpapers"),
            "ToggleEmojis": lambda: self.toggle_picker("emojis"),
            "ToggleSession": self.toggle_session,
        }

    def start(self):
        if self._owner:
            return
        self._stopped = False
        self.game.start()
        self.wallpaper_schedule.start()
        self._owner = Gio.bus_own_name(Gio.BusType.SESSION, NAME, Gio.BusNameOwnerFlags.DO_NOT_QUEUE,
                                       self._bus_acquired, self._name_acquired, self._name_lost)

    def _bus_acquired(self, connection, *_):
        self._bus = connection
        self._registration = connection.register_object(PATH, self._node.interfaces[0],
                                                          self._method, None, None)

    def _name_acquired(self, *_):
        self._owned = bool(self._registration)
        if self._owned:
            logger.info("[Panel IPC] Keyboard shortcuts ready")

    def _name_lost(self, *_):
        self._owned = False
        if not self._stopped:
            logger.warning("[Panel IPC] D-Bus name unavailable")

    def stop(self):
        self._stopped = True
        self._owned = False
        self.wallpaper_schedule.stop()
        self.game.stop()
        self.screenshots.stop()
        self.recording.stop()
        self.panel.envlight.child_window.window_switcher.cancel()
        try:
            self.panel.envlight.child_window._clipboard.close()
        except Exception:
            logger.warning("[Clipboard] No se pudo cerrar el historial normalmente")
        if self._registration and self._bus:
            self._bus.unregister_object(self._registration)
            self._registration = 0
        if self._owner:
            Gio.bus_unown_name(self._owner)
            self._owner = 0
        self._bus = None

    def _method(self, connection, sender, path, iface, method, params, invocation):
        if not self._owned or self._stopped:
            invocation.return_dbus_error(NAME + ".Unavailable", "Panel not ready")
            return
        action = self._actions.get(method)
        if action is None:
            invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", method)
            return
        try:
            action()
        except (RuntimeError, ValueError) as exc:
            invocation.return_dbus_error(NAME + ".Unavailable", str(exc))
        except Exception as exc:
            logger.warning(f"[Panel IPC] {method}: {type(exc).__name__}")
            invocation.return_dbus_error(NAME + ".Error", "Action failed")
        else:
            # Success means accepted, not that hardware or playback has finished.
            invocation.return_value(GLib.Variant("()", ()))

    def _close_other_popups(self, keep, *, close_overview=True):
        if close_overview:
            self.panel.envlight.child_window.window_switcher.cancel()
        for popup in (self.panel.control_center, self.panel.envlight, self.notifications,
                      getattr(self.panel, "session_menu", None), getattr(self.panel, "envsh_button_dropdown", None)):
            if popup is not None and popup is not keep and popup.is_visible():
                popup.toggle_mousecapture()

    def toggle_session(self):
        self._close_other_popups(self.panel.session_menu)
        self.panel.toggle_session_menu()

    def toggle_control_center(self):
        self._close_other_popups(self.panel.control_center)
        self.panel.toggle_control_page("home")

    def toggle_notifications(self):
        if self.notifications is None:
            raise RuntimeError("Notifications are disabled")
        self._close_other_popups(self.notifications)
        self.notifications.toggle_mousecapture()

    def toggle_picker(self, mode):
        capture = self.panel.envlight
        self._close_other_popups(capture, close_overview=mode != "windows")
        capture.child_window.toggle_mode(mode)

    def cycle_windows(self, direction):
        switcher = self.panel.envlight.child_window.window_switcher
        self._close_other_popups(None, close_overview=False)
        switcher.cycle(direction)

    def toggle_clipboard(self):
        self.toggle_picker("clipboard")

    def start_recording(self):
        self._close_other_popups(None)
        self.recording.start()

    def toggle_recording(self):
        if self.recording.busy:
            self.recording.stop_recording()
        else:
            self.start_recording()

    def screenshot(self, region):
        self._close_other_popups(None)
        self.screenshots.start(region)

    def adjust_brightness(self, delta):
        controller = self.panel.control_center.child_window.brightness
        if not controller.adjust_relative(delta):
            raise RuntimeError("Brightness controller is unavailable")

    def media(self, command):
        if command not in ("play-pause", "next", "previous"):
            raise ValueError("Unsupported media command")
        if self.notch is not None and self.notch._available_track is not None:
            self.notch.media_command(command)
            return
        # If the notch has not selected an MPRIS player yet, allow playerctl
        # to select one. Never perform subprocess work inside the GTK loop.
        def worker():
            try:
                subprocess.run(["playerctl", command], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=2, check=False)
            except (OSError, subprocess.SubprocessError):
                pass
        threading.Thread(target=worker, daemon=True).start()
