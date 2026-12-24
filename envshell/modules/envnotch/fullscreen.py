# SPDX-License-Identifier: AGPL-3.0-only
"""Event-driven fullscreen visibility, separate from presentation and manual hiding."""
import json
import subprocess
import threading

MODES = ("always", "hide", "osd")
DEFAULT = "hide"

def mode(value):
    return value if value in MODES else DEFAULT

def visible(policy, fullscreen, osd=False, recording=False):
    # A real capture indicator remains available even in strict fullscreen mode.
    return (mode(policy) == "always" or not fullscreen or recording
            or (mode(policy) == "osd" and osd))

def fullscreen_on_monitor(monitors, clients, geometry=None):
    from modules.envdock.dock_v4_support import select_monitor
    if not isinstance(monitors, list) or not isinstance(clients, list):
        raise ValueError("Invalid compositor state")
    monitor = select_monitor(monitors, geometry)
    if monitor is None:
        return False
    ids = {monitor.get("activeWorkspace", {}).get("id")}
    special = monitor.get("specialWorkspace", {}).get("id", 0)
    if special:
        ids.add(special)
    ids.discard(None)
    for client in clients:
        if (not client.get("mapped", True) or client.get("hidden", False)
                or client.get("monitor", monitor.get("id")) != monitor.get("id")
                or client.get("workspace", {}).get("id") not in ids):
            continue
        flag = client.get("fullscreen", 0)
        # Hyprland internal fullscreen state bit 2; 1 is merely maximized.
        if flag is True or (type(flag) is int and flag in (2, 3)):
            return True
    return False

def query(geometry):
    def get(kind):
        r = subprocess.run(["hyprctl", "-j", kind], capture_output=True, text=True,
                           timeout=2, check=True)
        return json.loads(r.stdout)
    return fullscreen_on_monitor(get("monitors"), get("clients"), geometry)

class FullscreenObserver:
    """Single in-flight query; share Fabric events, use a slow recovery timer."""
    EVENTS = ("ready", "fullscreen", "activewindowv2", "workspace", "workspacev2",
              "focusedmon", "focusedmonv2", "openwindow", "closewindow",
              "movewindow", "movewindowv2", "monitoradded", "monitorremoved",
              "activespecial", "activespecialv2")

    def __init__(self, geometry, callback):
        from gi.repository import GLib
        self.glib = GLib
        self.geometry, self.callback = geometry, callback
        self.closed = False
        self.timer = 0
        self.inflight = False
        self.generation = 0
        self.pending = False
        self.connection = None
        self.handlers = []
        try:
            from fabric.hyprland.widgets import get_hyprland_connection
            self.connection = get_hyprland_connection()
            for event in self.EVENTS:
                try:
                    self.handlers.append(self.connection.connect("event::" + event, self._event))
                except (TypeError, ValueError):
                    pass
        except Exception:
            pass
        self.fallback = GLib.timeout_add_seconds(5, self._fallback)
        self._schedule()

    def _event(self, *_):
        if not self.closed:
            self.glib.idle_add(self._schedule)

    def _schedule(self):
        if self.closed:
            return False
        self.generation += 1
        if self.inflight:
            self.pending = True
        elif not self.timer:
            self.timer = self.glib.timeout_add(80, self._refresh)
        return False

    def _fallback(self):
        if self.closed:
            return False
        if not self.timer and not self.inflight:
            self._schedule()
        return True

    def _refresh(self):
        self.timer = 0
        if self.closed:
            return False
        self.inflight = True
        generation = self.generation
        geometry = self.geometry()
        def work():
            try:
                result = query(geometry)
            except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
                result = False  # do not leave the notch permanently hidden on IPC failure
            if not self.closed:
                self.glib.idle_add(self._result, generation, result)
        threading.Thread(target=work, daemon=True).start()
        return False

    def _result(self, generation, result):
        self.inflight = False
        if self.closed:
            return False
        if generation == self.generation:
            self.callback(result)
        if self.pending:
            self.pending = False
            self._schedule()
        return False

    def close(self, *_):
        self.closed = True
        for ident in (self.timer, self.fallback):
            if ident:
                self.glib.source_remove(ident)
        self.timer = self.fallback = 0
        for ident in self.handlers:
            try:
                self.connection.disconnect(ident)
            except (TypeError, ValueError):
                pass
        self.handlers.clear()
