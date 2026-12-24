# SPDX-License-Identifier: AGPL-3.0-only
"""Prepare PyGObject's Gio/Gtk names before importing Fabric, without runtime I/O."""
import gi

gi.require_version("Gio", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gio

if not hasattr(Gio, "DesktopAppInfo"):
    gi.require_version("GioUnix", "2.0")
    from gi.repository import GioUnix

    Gio.DesktopAppInfo = GioUnix.DesktopAppInfo
