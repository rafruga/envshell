"""Event-driven presentation shared by EnvGame's GTK surfaces."""
import subprocess
import sys
import threading
from pathlib import Path
from gi.repository import Gtk, Pango, GLib
from utils.envgame_bus import NAME, PATH, game_state
from utils.app_scope import spawn_scoped

MODES = (("auto", "Auto"), ("on", "Activar"), ("off", "Desactivar"))

def style(widget, *names):
    for name in names:
        widget.get_style_context().add_class(name)
    return widget

def label(text="", *names):
    return style(Gtk.Label(label=text, xalign=0), *names)

def image(icon, size=20):
    widget = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
    widget.set_pixel_size(size)
    return widget

def status(state):
    if state.reason == "Panel no disponible":
        return "No disponible"
    return "Activo" if state.active else "En espera" if state.mode == "auto" else "Desactivado"

def effects(state):
    return (
        ("Avisos", "Silenciados" if state.quiet else "Normales"),
        ("Dock", "Oculto" if state.hide_dock else "Normal"),
        ("Visualizador", "Pausado" if state.reduce_motion else "Normal"),
    )

def summary(state):
    return " · ".join(value for _, value in effects(state)) if state.active else state.reason

class GameView:
    """No additional game detector, timer or FPS sampler."""
    def __init__(self, owner):
        self.owner = owner
        self.closed = False
        self.pending = False
        self.home = style(Gtk.Button(), "cc-game-entry", "cc-card")
        row = Gtk.Box(spacing=9)
        self.icon = style(image("input-gaming-symbolic", 21), "cc-game-icon")
        row.pack_start(self.icon, False, False, 0)
        row.pack_start(label("EnvGame", "cc-title"), True, True, 0)
        self.short = label("", "cc-muted")
        row.pack_start(self.short, False, False, 0)
        row.pack_start(image("go-next-symbolic", 14), False, False, 0)
        self.home.add(row)
        self.home.connect("clicked", lambda *_: owner._show_page("game"))
        self.detail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        back = style(Gtk.Button(label="‹  Volver a controles"), "cc-text-button")
        back.connect("clicked", lambda *_: owner._show_page("home"))
        self.detail.pack_start(back, False, False, 0)
        card = style(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9), "cc-card")
        heading = Gtk.Box(spacing=9)
        self.detail_icon = style(image("input-gaming-symbolic", 26), "cc-game-icon")
        heading.pack_start(self.detail_icon, False, False, 0)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        titles.pack_start(label("EnvGame", "cc-title"), False, False, 0)
        self.state = label("", "cc-muted")
        self.state.set_max_width_chars(23)
        self.state.set_ellipsize(Pango.EllipsizeMode.END)
        titles.pack_start(self.state, False, False, 0)
        heading.pack_start(titles, True, True, 0)
        card.pack_start(heading, False, False, 0)
        self.game = label("", "cc-muted")
        self.game.set_ellipsize(Pango.EllipsizeMode.END)
        self.game.set_max_width_chars(30)
        self.game.set_no_show_all(True)
        card.pack_start(self.game, False, False, 0)
        modes = style(Gtk.Box(spacing=4, homogeneous=True), "cc-game-modes")
        self.buttons = []
        for mode, caption in MODES:
            button = style(Gtk.Button(label=caption), "cc-game-mode")
            button.connect("clicked", lambda *_args, m=mode: self.set_mode(m))
            modes.pack_start(button, True, True, 0)
            self.buttons.append((mode, button))
        card.pack_start(modes, False, False, 0)
        self.detail.pack_start(card, False, False, 0)
        effect_card = style(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8), "cc-card")
        self.effects = []
        for name, value in effects(game_state.state):
            line = Gtk.Box(spacing=8)
            line.pack_start(label(name, "cc-title"), True, True, 0)
            val = label(value, "cc-muted")
            line.pack_end(val, False, False, 0)
            effect_card.pack_start(line, False, False, 0)
            self.effects.append(val)
        self.detail.pack_start(effect_card, False, False, 0)
        settings = style(Gtk.Button(label="Ajustes y rendimiento  ›"), "cc-text-button")
        settings.connect("clicked", self.open_settings)
        self.detail.pack_start(settings, False, False, 0)
        self.message = label("", "cc-muted")
        self.message.set_line_wrap(True)
        self.message.set_no_show_all(True)
        self.detail.pack_start(self.message, False, False, 0)
        self.refresh()
        self.handler = game_state.connect("changed", self.refresh)
        owner.connect("destroy", self.destroy)

    def destroy(self, *_):
        if not self.closed:
            self.closed = True
            game_state.disconnect(self.handler)

    def refresh(self, *_):
        if self.closed:
            return
        s = game_state.state
        self.short.set_text(status(s))
        self.state.set_text(status(s) + " · " + s.reason)
        self.state.set_tooltip_text(self.state.get_text())
        self.game.set_text(s.game)
        self.game.set_tooltip_text(s.game or None)
        self.game.set_visible(bool(s.game))
        self.home.set_tooltip_text(s.reason + ((" · " + s.game) if s.game else ""))
        for icon in (self.icon, self.detail_icon):
            ctx = icon.get_style_context()
            (ctx.add_class if s.active else ctx.remove_class)("cc-game-live")
        for (mode, button) in self.buttons:
            ctx = button.get_style_context()
            (ctx.add_class if mode == s.mode else ctx.remove_class)("cc-game-selected")
            button.set_sensitive(not self.pending and s.reason != "Panel no disponible")
        for (_, value), widget in zip(effects(s), self.effects):
            widget.set_text(value)

    def notify(self, message):
        self.message.set_text(message)
        self.message.set_visible(bool(message))

    def open_settings(self, *_):
        try:
            spawn_scoped([sys.executable, str(Path(__file__).with_name("envsettings.py")), "--page", "game"])
        except (OSError, ValueError):
            self.notify("No se pudo abrir EnvSettings.")
            return
        self.owner.hide_controlcenter()

    def set_mode(self, mode):
        if self.pending or self.closed or mode not in dict(MODES):
            return
        self.pending = True
        self.notify("")
        self.refresh()
        def worker():
            error = False
            try:
                subprocess.run(["busctl", "--user", "--timeout=3s", "call", NAME, PATH, NAME,
                                "SetMode", "s", mode], capture_output=True, timeout=4, check=True)
            except (OSError, subprocess.SubprocessError):
                error = True
            def done():
                if not self.closed:
                    self.pending = False
                    self.refresh()
                    if error: self.notify("No se pudo cambiar el modo.")
                return False
            GLib.idle_add(done)
        threading.Thread(target=worker, daemon=True).start()
