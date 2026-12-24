"""Theme-aware status glyphs. Real app icons and the tray are independent."""
from pathlib import Path

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GdkPixbuf, GLib, Gtk

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "svgs"
STATUS = {
    "wifi": (
        (("network-wireless-signal-excellent-symbolic", "network-wireless-symbolic"), "wifi-clear.svg"),
        (("network-wireless-offline-symbolic", "network-wireless-signal-none-symbolic"), "wifi-off-clear.svg"),
    ),
    "bluetooth": (
        (("bluetooth-symbolic",), "bluetooth-clear.svg"),
        (("bluetooth-disabled-symbolic", "bluetooth-offline-symbolic"), "bluetooth-off-clear.svg"),
    ),
    "search": (
        (("system-search-symbolic", "edit-find-symbolic"), "search.svg"),
        (("system-search-symbolic", "edit-find-symbolic"), "search.svg"),
    ),
}


def update_status_icon(image, kind, enabled=True, size=16):
    """Try the current GTK theme, then the existing project SVG at the same size."""
    names, fallback = STATUS[kind][0 if enabled else 1]
    theme = Gtk.IconTheme.get_default()
    if theme is not None:
        for name in names:
            if theme.has_icon(name):
                image.set_from_icon_name(name, Gtk.IconSize.MENU)
                image.set_pixel_size(size)
                return
    try:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(ASSETS / fallback), size, size, True)
        image.set_from_pixbuf(pixbuf)
    except GLib.Error:
        # Keep GTK's regular missing-icon handling if the bundled asset is absent.
        image.set_from_icon_name(names[0], Gtk.IconSize.MENU)
        image.set_pixel_size(size)


def status_icon(kind, enabled=True, size=16, name=None):
    image = Gtk.Image()
    if name:
        image.set_name(name)
    update_status_icon(image, kind, enabled, size)
    image.show()
    return image
