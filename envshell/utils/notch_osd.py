"""Share actual audio and confirmed monitor levels with the notch."""
from dataclasses import dataclass
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GObject, Gtk


@dataclass(frozen=True)
class Presentation:
    icon: str
    fraction: float
    value: str
    description: str


def presentation(kind, level, muted=False):
    level = max(0, int(level))
    if kind == "brightness":
        level = min(100, level)
        return Presentation("display-brightness-symbolic", level / 100.0,
                            f"{level}%", "Brillo")
    if kind != "volume":
        raise ValueError("Unknown OSD kind")
    icon = ("audio-volume-muted-symbolic" if muted or level == 0 else
            "audio-volume-low-symbolic" if level < 34 else
            "audio-volume-medium-symbolic" if level < 67 else
            "audio-volume-high-symbolic")
    return Presentation(icon, 0.0 if muted else min(100, level) / 100.0,
                        "Silencio" if muted else f"{level}%", "Volumen")


class NotchOsdBus(GObject.Object):
    __gsignals__ = {
        "present": (GObject.SignalFlags.RUN_FIRST, None, (str, int, bool)),
    }

    def publish(self, kind, level, muted=False):
        # Audio and DDC callers already dispatch completion on the GTK main loop.
        if kind not in ("volume", "brightness"):
            return
        self.emit("present", kind, max(0, min(999, int(level))), bool(muted))


notch_osd = NotchOsdBus()

CSS = b"""
#notch-osd-icon {
    color: #eeeeee;
}
#notch-osd-value {
    font-family: "Adwaita Sans", sans-serif;
    font-size: 12px;
    font-weight: 600;
    color: #eeeeee;
}
#notch-osd-bar trough {
    min-width: 28px;
    min-height: 5px;
    border: none;
    box-shadow: none;
    background: #383838;
    border-radius: 6px;
}
#notch-osd-bar progress {
    min-height: 5px;
    border: none;
    box-shadow: none;
    background: #c5d9e0;
    border-radius: 6px;
}
"""


class NotchOsdRow(Gtk.Box):
    """Fixed-height status row. No input grab, hardware I/O or polling."""
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.set_size_request(-1, 24)
        self.set_margin_start(10)
        self.set_margin_end(10)
        self.icon = Gtk.Image()
        self.icon.set_name("notch-osd-icon")
        self.icon.set_pixel_size(16)
        self.value = Gtk.Label(label="")
        self.value.set_name("notch-osd-value")
        self.value.set_width_chars(6)
        self.value.set_xalign(1)
        self.bar = Gtk.ProgressBar()
        self.bar.set_name("notch-osd-bar")
        self.bar.set_hexpand(True)
        self.bar.set_size_request(30, -1)
        self.bar.set_valign(Gtk.Align.CENTER)
        self.bar.set_show_text(False)
        self.pack_start(self.icon, False, False, 0)
        self.pack_start(self.bar, True, True, 0)
        self.pack_end(self.value, False, False, 0)
        self._provider = Gtk.CssProvider()
        self._provider.load_from_data(CSS)
        for widget in (self.icon, self.value, self.bar):
            widget.get_style_context().add_provider(self._provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self.icon.show()
        self.bar.show()
        self.value.show()
        self.set_no_show_all(True)
        self.hide()

    def display(self, kind, level, muted=False):
        state = presentation(kind, level, muted)
        self.icon.set_from_icon_name(state.icon, Gtk.IconSize.MENU)
        self.icon.set_pixel_size(16)
        self.bar.set_fraction(state.fraction)
        self.value.set_text(state.value)
        self.set_tooltip_text(state.description + " · " + state.value)
        self.get_accessible().set_name(state.description + " " + state.value)
