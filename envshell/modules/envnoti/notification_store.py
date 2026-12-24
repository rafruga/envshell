"""Bounded, in-memory freedesktop notification service for EnvShell."""
from dataclasses import dataclass, field
from datetime import datetime
from gi.repository import Gio, GLib, GObject, GdkPixbuf
from loguru import logger

NAME = "org.freedesktop.Notifications"
PATH = "/org/freedesktop/Notifications"
XML = """<node><interface name="org.freedesktop.Notifications">
<method name="GetCapabilities"><arg type="as" direction="out"/></method>
<method name="Notify">
<arg type="s" direction="in"/><arg type="u" direction="in"/>
<arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="as" direction="in"/>
<arg type="a{sv}" direction="in"/><arg type="i" direction="in"/>
<arg type="u" direction="out"/>
</method>
<method name="CloseNotification"><arg type="u" direction="in"/></method>
<method name="GetServerInformation"><arg type="s" direction="out"/><arg type="s" direction="out"/><arg type="s" direction="out"/><arg type="s" direction="out"/></method>
<signal name="NotificationClosed"><arg type="u"/><arg type="u"/></signal>
<signal name="ActionInvoked"><arg type="u"/><arg type="s"/></signal>
</interface></node>"""


@dataclass
class Notice:
    id: int
    sender: str
    app: str
    icon: str
    title: str
    body: str
    actions: tuple
    resident: bool
    transient: bool
    urgent: bool
    timestamp: datetime = field(default_factory=datetime.now)
    active: bool = True
    unread: bool = True
    timer: int = 0
    deadline_us: int = 0
    remaining_ms: int = 0
    image: tuple | None = None


def decode_image(hints):
    data = hints.get("image-data") or hints.get("image_data") or hints.get("icon_data")
    if not isinstance(data, (tuple, list)) or len(data) != 7:
        return None
    w, h, stride, alpha, bits, channels, pixels = data
    if not (isinstance(w, int) and isinstance(h, int) and 0 < w <= 512 and 0 < h <= 512
            and bits == 8 and channels == (4 if alpha else 3)
            and w*channels <= stride <= 4096 and
            (h-1)*stride+w*channels <= len(pixels) <= h*stride):
        return None
    # Retain only the image size actually drawn by toast/history (48 px).
    # Keep the original aspect ratio and alpha, not the full attachment.
    if max(w, h) <= 48:
        # Remove excessive source row padding even for small images.
        raw = bytes(pixels)
        packed = b"".join(raw[y*stride:y*stride+w*channels] for y in range(h))
        return (w, h, w*channels, bool(alpha), packed)
    try:
        pix = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(pixels)),
                GdkPixbuf.Colorspace.RGB, bool(alpha), 8, w, h, stride)
        factor = 48 / max(w, h)
        preview = pix.scale_simple(max(1, round(w*factor)), max(1, round(h*factor)),
                                   GdkPixbuf.InterpType.BILINEAR)
        if preview is None:
            return None
        return (preview.get_width(), preview.get_height(), preview.get_rowstride(),
                bool(alpha), bytes(preview.get_pixels()))
    except (GLib.Error, ValueError, TypeError, MemoryError):
        return None


class NotificationStore(GObject.Object):
    __gsignals__ = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "received": (GObject.SignalFlags.RUN_FIRST, None, (GObject.TYPE_UINT,)),
        "toggle-requested": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }
    def __init__(self):
        super().__init__()
        self.owned = False
        self.center_visible = False
        self.records = {}
        self.muted_apps = set()
        self._next = 1
        self._owner = 0
        self._bus = None
        self._registration = 0
        self._node = Gio.DBusNodeInfo.new_for_xml(XML)

    @property
    def history(self):
        return sorted((n for n in self.records.values() if not n.transient),
                      key=lambda n: n.timestamp, reverse=True)

    @property
    def unread_count(self):
        return sum(n.unread for n in self.history)

    def start(self):
        if not self._owner:
            # Join the normal waiting queue. Do not replace an existing daemon.
            self._owner = Gio.bus_own_name(Gio.BusType.SESSION, NAME, Gio.BusNameOwnerFlags.NONE,
                                           self._bus_acquired, self._name_acquired, self._name_lost)

    def stop(self):
        self.owned = False
        for notice in self.records.values():
            self._cancel_timer(notice)
        self.records.clear()
        self.muted_apps.clear()
        if self._registration and self._bus:
            self._bus.unregister_object(self._registration)
            self._registration = 0
        if self._owner:
            Gio.bus_unown_name(self._owner)
            self._owner = 0
        self._bus = None
        self.emit("changed")

    def _bus_acquired(self, connection, *_):
        self._bus = connection
        self._registration = connection.register_object(PATH, self._node.interfaces[0],
                                                          self._method, None, None)

    def _name_acquired(self, *_):
        self.owned = bool(self._registration)
        logger.info("[Notifications] EnvShell owns org.freedesktop.Notifications")
        self.emit("changed")

    def _name_lost(self, *_):
        self.owned = False
        # Action IDs belong to the daemon that created them; invalidate live actions
        # if the session bus disconnects or another daemon becomes owner.
        for notice in list(self.records.values()):
            self._cancel_timer(notice)
            notice.active = False
            if notice.transient:
                self.records.pop(notice.id, None)
        logger.info("[Notifications] Waiting for the existing notification daemon")
        self.emit("changed")

    def _method(self, connection, sender, path, iface, method, params, invocation):
        if not self.owned:
            invocation.return_dbus_error(NAME + ".NotOwner", "EnvShell is not the active daemon")
            return
        try:
            if method == "GetCapabilities":
                invocation.return_value(GLib.Variant("(as)", (["body", "actions", "icon-static"],)))
            elif method == "GetServerInformation":
                invocation.return_value(GLib.Variant("(ssss)", ("EnvShell", "EnvShell", "1.4", "1.2")))
            elif method == "Notify":
                record = self.add(sender, *params.unpack())
                invocation.return_value(GLib.Variant("(u)", (record.id,)))
                self.emit("received", record.id)
                self.emit("changed")
            elif method == "CloseNotification":
                (nid,) = params.unpack()
                notice = self.records.get(nid)
                if notice and notice.active and notice.sender == sender:
                    self.close(nid, 3, remove=False)
                invocation.return_value(GLib.Variant("()", ()))
            else:
                invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", method)
        except Exception as exc:
            logger.warning(f"[Notifications] {type(exc).__name__}")
            invocation.return_dbus_error(NAME + ".Error", "Could not process the notification")

    def _cancel_timer(self, notice):
        if notice.timer:
            GLib.source_remove(notice.timer)
            notice.timer = 0
        notice.deadline_us = 0
        notice.remaining_ms = 0

    def _schedule(self, notice, milliseconds):
        delay = max(1, min(int(milliseconds), 86400000))
        notice.deadline_us = GLib.get_monotonic_time() + delay * 1000
        notice.timer = GLib.timeout_add(delay, self._expire, notice.id)

    def pause(self, notice):
        if self.records.get(notice.id) is not notice or not notice.active or not notice.timer:
            return
        remaining = max(100, (notice.deadline_us - GLib.get_monotonic_time()) // 1000)
        self._cancel_timer(notice)
        notice.remaining_ms = remaining

    def resume(self, notice):
        if self.records.get(notice.id) is not notice or not notice.active or not notice.remaining_ms:
            return
        remaining = notice.remaining_ms
        notice.remaining_ms = 0
        self._schedule(notice, remaining)

    def toggle_app_mute(self, app):
        if app in self.muted_apps:
            self.muted_apps.remove(app)
        else:
            self.muted_apps.add(app)
        self.emit("changed")

    def unmute_all(self):
        if self.muted_apps:
            self.muted_apps.clear()
            self.emit("changed")

    def toast_allowed(self, notice):
        return notice is not None and (notice.urgent or notice.app not in self.muted_apps)

    def add(self, sender, app, replace, icon, title, body, actions, hints, expire):
        prev = self.records.get(replace)
        if prev and prev.active and prev.sender == sender:
            nid = prev.id
            self._cancel_timer(prev)
        else:
            nid = self._next
            self._next = 1 if nid == 4294967295 else nid + 1
            while self._next in self.records:
                self._next = 1 if self._next == 4294967295 else self._next + 1
        pairs = tuple((str(k)[:100], str(v)[:100]) for k,v in zip(actions[::2], actions[1::2]))[:8]
        transient = bool(hints.get("transient", False))
        urgent = hints.get("urgency") == 2
        try:
            preview = decode_image(hints)
        except (ValueError, TypeError, OverflowError):
            preview = None
        notice = Notice(nid, sender, str(app or "Aplicación")[:100], str(icon)[:500],
                        str(title)[:300], str(body)[:2400], pairs,
                        bool(hints.get("resident", False)), transient, urgent,
                        unread=not self.center_visible and not transient, image=preview)
        self.records[nid] = notice
        # Keep at most 80 entries, including transient and active notifications.
        if len(self.records) > 80:
            oldest = min(self.records.values(), key=lambda n: n.timestamp)
            self.close(oldest.id, 4, remove=True, emit=False)
        if expire < 0:
            expire = 0 if urgent else 8000
        if expire > 0:
            self._schedule(notice, expire)
        return notice

    def _expire(self, nid):
        if nid in self.records:
            self.records[nid].timer = 0
            self.close(nid, 1, remove=False)
        return False

    def _signal(self, signal, signature, values):
        if self.owned and self._bus:
            try:
                self._bus.emit_signal(None, PATH, NAME, signal, GLib.Variant(signature, values))
            except GLib.Error:
                pass

    def close(self, nid, reason=2, remove=True, emit=True):
        notice = self.records.get(nid)
        if notice is None:
            return
        self._cancel_timer(notice)
        if notice.active:
            notice.active = False
            self._signal("NotificationClosed", "(uu)", (nid, reason))
        if remove or notice.transient:
            self.records.pop(nid, None)
        if emit:
            self.emit("changed")

    def action(self, nid, key):
        n = self.records.get(nid)
        if not self.owned or not n or not n.active or key not in dict(n.actions):
            return
        self._signal("ActionInvoked", "(us)", (nid, key))
        if not n.resident:
            self.close(nid, 2, remove=False)

    def clear(self):
        for nid in list(self.records):
            self.close(nid, 2, remove=True, emit=False)
        self.emit("changed")

    def mark_read(self):
        if any(n.unread for n in self.records.values()):
            for n in self.records.values():
                n.unread = False
            self.emit("changed")


notifications = NotificationStore()
