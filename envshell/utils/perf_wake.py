"""Coalesced D-Bus wakeups; callers retain a periodic fallback."""
import threading
import time
from gi.repository import Gio, GLib

PROPS = "org.freedesktop.DBus.Properties"
DBUS = "org.freedesktop.DBus"
MPRIS = "org.mpris.MediaPlayer2"
NM = "org.freedesktop.NetworkManager"

class WakeBus:
    def __init__(self, kind):
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.bus = None
        self.subscriptions = []
        self.kind = kind
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION if kind == "media" else Gio.BusType.SYSTEM, None)
            if kind == "media":
                self._subscribe(None, PROPS, "PropertiesChanged", "/org/mpris/MediaPlayer2", MPRIS+".Player")
                self._subscribe(None, MPRIS+".Player", "Seeked", "/org/mpris/MediaPlayer2")
                self._subscribe(DBUS, DBUS, "NameOwnerChanged", "/org/freedesktop/DBus", MPRIS,
                                Gio.DBusSignalFlags.MATCH_ARG0_NAMESPACE)
            else:
                for interface in (NM, NM+".Device", NM+".Device.Wireless"):
                    self._subscribe(NM, PROPS, "PropertiesChanged", None, interface)
                self._subscribe("org.bluez", PROPS, "PropertiesChanged", None, "org.bluez.Adapter1")
                for signal in ("InterfacesAdded", "InterfacesRemoved"):
                    self._subscribe("org.bluez", "org.freedesktop.DBus.ObjectManager", signal)
                for service in (NM, "org.bluez"):
                    self._subscribe(DBUS, DBUS, "NameOwnerChanged", "/org/freedesktop/DBus", service)
        except (GLib.Error, AttributeError, TypeError):
            self._unsubscribe()
            self.bus = None  # original polling cadence remains the fallback

    def _subscribe(self, sender, interface, member, path=None, arg0=None, flags=Gio.DBusSignalFlags.NONE):
        ident = self.bus.signal_subscribe(sender, interface, member, path, arg0, flags, self._changed)
        self.subscriptions.append(ident)

    def _changed(self, _conn, _sender, _path, _iface, member, parameters, *_):
        if self.stop.is_set():
            return
        if self.kind == "status" and member == "PropertiesChanged":
            try:
                interface, changed, invalid = parameters.unpack()
                names = set(changed) | set(invalid)
                # Ignore noisy counters, scan progress, device RSSI and battery updates.
                significant = {
                    NM: {"State", "Connectivity", "PrimaryConnection", "ActiveConnections", "WirelessEnabled", "NetworkingEnabled"},
                    NM+".Device": {"State", "ActiveConnection", "Interface"},
                    NM+".Device.Wireless": {"ActiveAccessPoint"},
                    "org.bluez.Adapter1": {"Powered"},
                }
                if not names.intersection(significant.get(interface, set())):
                    return
            except (TypeError, ValueError, AttributeError):
                return
        self.wake.set()

    @property
    def ready(self):
        return bool(self.bus is not None and self.subscriptions and not self.bus.is_closed())

    def wait(self, interval, started, minimum=.4):
        # The caller clears the event before each read. Any signal during the read
        # will schedule one more pass, never an unbounded number of workers.
        self.wake.wait(interval)
        remaining = max(0., minimum - (time.monotonic() - started))
        if remaining:
            self.stop.wait(remaining)
        return not self.stop.is_set()

    def _unsubscribe(self):
        if self.bus is not None:
            for ident in self.subscriptions:
                self.bus.signal_unsubscribe(ident)
        self.subscriptions.clear()

    def close(self):
        self.stop.set()
        self.wake.set()
        self._unsubscribe()
