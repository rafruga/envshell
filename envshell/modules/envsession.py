"""A small session popup; destructive actions are local, explicit and confirmed."""
import threading
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gtk, GtkLayerShell, GLib
from fabric.widgets.wayland import WaylandWindow as Window
from utils.session_actions import launch, report

OPTIONS = (
    ("lock", "Bloquear", "system-lock-screen-symbolic", ""),
    ("suspend", "Suspender", "weather-clear-night-symbolic", "Se bloqueará la sesión antes de suspender."),
    ("logout", "Cerrar sesión", "system-log-out-symbolic", "Las aplicaciones abiertas se cerrarán. Guardá tu trabajo."),
    ("reboot", "Reiniciar", "system-reboot-symbolic", "Se cerrarán las aplicaciones y se reiniciará el equipo."),
    ("poweroff", "Apagar", "system-shutdown-symbolic", "Se cerrarán las aplicaciones y se apagará el equipo."),
)


def styled(widget, name):
    widget.get_style_context().add_class(name)
    return widget


class SessionMenu(Window):
    def __init__(self, **kwargs):
        super().__init__(layer="top", anchor="center", exclusivity="none",
                         name="env-session", title="EnvShell · Sesión",
                         keyboard_mode="none", visible=False, all_visible=False, **kwargs)
        GtkLayerShell.set_namespace(self, "envshell-session")
        self._pending = None
        self._capture = None
        self.surface = styled(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14), "session-surface")
        self.surface.set_size_request(340, -1)
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(120)
        self.stack.set_homogeneous(True)
        home = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        home.pack_start(styled(Gtk.Label(label="Energía y sesión", xalign=0), "session-title"), False, False, 0)
        for action, label, icon, description in OPTIONS:
            button = styled(Gtk.Button(), "session-action")
            if action == "poweroff":
                styled(button, "session-danger")
            box = Gtk.Box(spacing=11)
            glyph = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU)
            glyph.set_pixel_size(19)
            box.pack_start(glyph, False, False, 0)
            box.pack_start(Gtk.Label(label=label, xalign=0), True, True, 0)
            button.add(box)
            button.connect("clicked", self._choose, action)
            home.pack_start(button, False, False, 0)
        confirmation = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.confirm_title = styled(Gtk.Label(xalign=0), "session-title")
        self.confirm_text = styled(Gtk.Label(xalign=0), "session-description")
        self.confirm_text.set_line_wrap(True)
        self.confirm_text.set_max_width_chars(35)
        confirmation.pack_start(self.confirm_title, False, False, 0)
        confirmation.pack_start(self.confirm_text, True, True, 0)
        buttons = Gtk.Box(spacing=8, homogeneous=True)
        self.cancel = styled(Gtk.Button(label="Cancelar"), "session-action")
        self.cancel.connect("clicked", self._back)
        self.confirm = styled(styled(Gtk.Button(label="Continuar"), "session-action"), "session-confirm")
        self.confirm.connect("clicked", self._commit)
        buttons.pack_start(self.cancel, True, True, 0)
        buttons.pack_start(self.confirm, True, True, 0)
        confirmation.pack_end(buttons, False, False, 0)
        self.stack.add_named(home, "home")
        self.stack.add_named(confirmation, "confirmation")
        self.surface.pack_start(self.stack, True, True, 0)
        self.children = self.surface
        self.surface.show_all()
        self.stack.set_visible_child_name("home")

    def _init_mousecapture(self, capture):
        self._capture = capture
        self.add_keybinding("Escape", self._escape)

    def _set_mousecapture(self, visible):
        self._pending = None
        self.stack.set_visible_child_name("home")
        self.keyboard_mode = "exclusive" if visible else "none"
        self.pass_through = not visible
        self.set_visible(visible)

    def _hide(self):
        if self._capture and self._capture.is_visible():
            self._capture.toggle_mousecapture()

    def _escape(self, *_):
        if self._pending:
            self._back()
        else:
            self._hide()

    def _back(self, *_):
        self._pending = None
        self.stack.set_visible_child_name("home")

    def _choose(self, _button, action):
        if action == "lock":
            self._hide()
            self._dispatch(action)
            return
        for key, title, _, info in OPTIONS:
            if action == key:
                self._pending = key
                self.confirm_title.set_text("¿" + title + "?")
                self.confirm_text.set_text(info)
                self.confirm.set_label(title)
                self.stack.set_visible_child_name("confirmation")
                GLib.idle_add(self._focus_cancel)
                return

    def _focus_cancel(self):
        self.cancel.grab_focus()
        return False

    def _commit(self, *_):
        action = self._pending
        if action not in ("suspend", "logout", "reboot", "poweroff"):
            return
        self._pending = None
        self._hide()
        self._dispatch(action)

    def _dispatch(self, action):
        try:
            process = launch(action)
        except (OSError, ValueError) as exc:
            threading.Thread(target=report, args=(str(exc),), daemon=True).start()
            return
        threading.Thread(target=process.wait, daemon=True).start()
