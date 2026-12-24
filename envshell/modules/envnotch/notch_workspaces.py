"""Small GTK workspace switcher backed by Hyprland's event socket."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import socket
import subprocess
import threading
import time

from gi.repository import Gtk, GLib

EVENTS = {
    "workspace", "workspacev2", "focusedmon", "focusedmonv2",
    "openwindow", "closewindow", "movewindow", "movewindowv2",
    "createworkspace", "createworkspacev2", "destroyworkspace",
    "destroyworkspacev2", "moveworkspace", "moveworkspacev2",
    "renameworkspace", "monitoradded", "monitorremoved",
}


@dataclass(frozen=True)
class WorkspaceState:
    active_id: int
    active_name: str
    occupied: frozenset


def workspace_group(active_id):
    # Default 1–4; if the user navigates beyond it, show the current group of four.
    first = ((active_id - 1) // 4) * 4 + 1 if active_id > 0 else 1
    return tuple(range(first, first + 4))


def get_state():
    try:
        active = json.loads(subprocess.check_output(
            ["hyprctl", "-j", "activeworkspace"], text=True, timeout=2,
            stderr=subprocess.DEVNULL,
        ))
        spaces = json.loads(subprocess.check_output(
            ["hyprctl", "-j", "workspaces"], text=True, timeout=2,
            stderr=subprocess.DEVNULL,
        ))
        active_id = int(active["id"])
        occupied = frozenset(int(w["id"]) for w in spaces if int(w.get("windows", 0)) > 0)
        return WorkspaceState(active_id, str(active.get("name", active_id)), occupied)
    except (KeyError, TypeError, ValueError, AttributeError, OSError, subprocess.SubprocessError):
        return None


def switch_workspace(workspace_id):
    if not isinstance(workspace_id, int) or workspace_id <= 0:
        return False
    try:
        result = subprocess.run(
            ["hyprctl", "eval", f"hl.dispatch(hl.dsp.focus({{ workspace = {workspace_id} }}))"],
            capture_output=True, text=True, timeout=2,
        )
        return result.returncode == 0 and result.stdout.strip().lower() == "ok"
    except (OSError, subprocess.SubprocessError):
        return False


class WorkspaceObserver:
    """Event-driven updates, with periodic resync and a fallback on disconnect."""
    def __init__(self, callback):
        self.callback = callback
        self.stop = threading.Event()
        self.last = None
        self.first = True
        threading.Thread(target=self._run, daemon=True).start()

    def close(self):
        self.stop.set()

    def _publish(self):
        state = get_state()
        if self.stop.is_set():
            return
        if self.first or state != self.last:
            self.first = False
            self.last = state
            GLib.idle_add(self._deliver, state)

    def _deliver(self, state):
        if not self.stop.is_set():
            self.callback(state)
        return False

    def _run(self):
        runtime = os.environ.get("XDG_RUNTIME_DIR")
        signature = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
        path = Path(runtime) / "hypr" / signature / ".socket2.sock" if runtime and signature else None
        while not self.stop.is_set():
            if path is None:
                self._publish()
                self.stop.wait(1)
                continue
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                    sock.settimeout(1.0)
                    sock.connect(str(path))
                    self._publish()
                    last_refresh = time.monotonic()
                    pending = False
                    buffer = b""
                    while not self.stop.is_set():
                        try:
                            sock.settimeout(0.08 if pending else 1.0)
                            data = sock.recv(65536)
                            if not data:
                                break
                            buffer += data
                            lines = buffer.split(b"\n")
                            buffer = lines.pop()
                            for line in lines:
                                event = line.partition(b">>")[0].decode("ascii", errors="ignore")
                                if event in EVENTS:
                                    pending = True
                        except socket.timeout:
                            pass
                        now = time.monotonic()
                        if (pending and now - last_refresh >= 0.06) or now - last_refresh >= 10:
                            self._publish()
                            last_refresh = time.monotonic()
                            pending = False
            except OSError:
                pass
            if not self.stop.is_set():
                self._publish()
                self.stop.wait(1)


class WorkspaceDot(Gtk.Button):
    def __init__(self, callback):
        super().__init__()
        self.workspace_id = None
        self.color = (0.29, 0.31, 0.33)
        self.set_relief(Gtk.ReliefStyle.NONE)
        self.set_can_focus(False)
        self.get_style_context().add_class("env-workspace-dot")
        area = Gtk.DrawingArea()
        area.set_size_request(15, 20)
        area.connect("draw", self._draw)
        self.add(area)
        self.area = area
        self.connect("clicked", callback)

    def _draw(self, area, cr):
        cr.set_source_rgb(*self.color)
        cr.arc(area.get_allocated_width() / 2.0, area.get_allocated_height() / 2.0,
               3.2, 0, 6.283185)
        cr.fill()
        return False

    def update_dot(self, workspace_id, color, tooltip):
        self.workspace_id = workspace_id
        self.color = color
        self.set_tooltip_text(tooltip)
        self.area.queue_draw()


class WorkspaceSwitcher(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.set_halign(Gtk.Align.END)
        self.set_valign(Gtk.Align.CENTER)
        self.set_hexpand(False)
        self.set_margin_end(7)
        self.state = None
        self.closed = False
        self.open = False
        self._dispatching = False

        self._provider = Gtk.CssProvider()
        self._provider.load_from_data(b"""
            button.env-workspace-dot {
                min-width: 0;
                min-height: 0;
                padding: 0;
                margin: 0;
                border: none;
                border-radius: 6px;
                background: transparent;
                background-image: none;
                box-shadow: none;
            }
            button.env-workspace-dot:hover {
                background-color: rgba(255,255,255,0.10);
            }
        """)
        group = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=1)
        self.other_dots = []
        for _ in range(3):
            dot = self.make_dot(self.choose_workspace)
            self.other_dots.append(dot)
            group.pack_start(dot, False, False, 0)
        group.show_all()

        self.revealer = Gtk.Revealer()
        self.revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_LEFT)
        self.revealer.set_transition_duration(180)
        self.revealer.add(group)
        self.revealer.set_reveal_child(False)
        self.pack_start(self.revealer, False, False, 0)

        self.current = self.make_dot(self.toggle)
        self.current.update_dot(None, (0.29, 0.31, 0.33), "Escritorio actual: esperando Hyprland")
        self.pack_start(self.current, False, False, 0)
        self.show_all()
        self.current.set_sensitive(False)
        self.observer = WorkspaceObserver(self.on_state)
        self.connect("destroy", self.on_destroy)

    def make_dot(self, callback):
        dot = WorkspaceDot(callback)
        dot.get_style_context().add_provider(self._provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        return dot

    def on_destroy(self, *_):
        self.closed = True
        self.observer.close()

    def set_open(self, opened):
        self.open = bool(opened)
        self.revealer.set_reveal_child(self.open)

    def toggle(self, *_):
        if self.state is not None:
            self.set_open(not self.open)

    def on_state(self, state):
        if self.closed:
            return
        self.state = state
        self.current.set_sensitive(state is not None)
        if state is None:
            self.set_open(False)
            self.current.update_dot(None, (0.29, 0.31, 0.33), "Hyprland: estado no disponible")
            return
        self.current.update_dot(
            state.active_id, (1.0, 0.624, 0.263),
            f"Escritorio {state.active_name} (activo) · clic para mostrar/ocultar"
        )
        choices = [number for number in workspace_group(state.active_id) if number != state.active_id][:3]
        for dot, number in zip(self.other_dots, choices):
            occupied = number in state.occupied
            color = (0.66, 0.68, 0.71) if occupied else (0.32, 0.34, 0.37)
            dot.update_dot(number, color, f"Escritorio {number} · " + ("con ventanas" if occupied else "vacio"))

    def choose_workspace(self, dot):
        workspace_id = dot.workspace_id
        if self.closed or self._dispatching or workspace_id is None:
            return
        self._dispatching = True
        self.set_open(False)
        def run():
            ok = switch_workspace(workspace_id)
            GLib.idle_add(self.finished_dispatch, ok)
        threading.Thread(target=run, daemon=True).start()

    def finished_dispatch(self, ok):
        self._dispatching = False
        if not ok and not self.closed:
            print("[Notch] No se pudo cambiar de escritorio.")
        return False
