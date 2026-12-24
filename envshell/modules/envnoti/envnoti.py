# Modified for the independent Rafruwu EnvShell adaptation (2026). See repository NOTICE and CREDITS.md; original notices retained.
"""EnvShell notification toasts, using the shared session notification store."""
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from datetime import datetime
from gi.repository import Gtk, GLib, Gdk, GdkPixbuf, Pango, GtkLayerShell
from fabric.widgets.wayland import WaylandWindow as Window
from utils.roam import envshell_service
from .notification_store import notifications
from utils.envgame_bus import game_state

NOTIFICATION_WIDTH = 352
NOTIFICATION_IMAGE_SIZE = 48
NOTIFICATION_TIMEOUT = 8000


def styled(widget, *classes):
    ctx=widget.get_style_context()
    for name in classes:
        ctx.add_class(name)
    return widget


def text(value, cls, lines=1):
    label=styled(Gtk.Label(label=value, xalign=0),cls)
    label.set_line_wrap(True)
    label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    label.set_max_width_chars(38)
    label.set_lines(lines)
    label.set_ellipsize(Pango.EllipsizeMode.END)
    return label


def icon(name,size):
    img=Gtk.Image.new_from_icon_name(name, Gtk.IconSize.BUTTON)
    img.set_pixel_size(size)
    return img


def relative_time(timestamp, now=None):
    now = now or datetime.now()
    seconds = max(0, int((now - timestamp).total_seconds()))
    if seconds < 60:
        return "Ahora"
    if seconds < 3600:
        return f"Hace {seconds // 60} min"
    if now.date() == timestamp.date():
        return timestamp.strftime("%H:%M")
    if (now.date() - timestamp.date()).days == 1:
        return "Ayer"
    return timestamp.strftime("%d/%m")


def app_glyph(n, size=22):
    name = n.icon
    theme = Gtk.IconTheme.get_default()
    if not name or "/" in name or not theme or not theme.has_icon(name):
        name = "dialog-information-symbolic"
    return icon(name, size)


def notice_card(n, *, toast=False):
    card=styled(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7),
                "env-notice", "env-toast" if toast else "env-history-card")
    if n.urgent:
        card.get_style_context().add_class("env-notice-urgent")
    card.set_size_request(NOTIFICATION_WIDTH-22, -1)
    top=Gtk.Box(spacing=7)
    title=text(n.title or n.app,"env-notice-title",2)
    title.set_tooltip_text(n.title or n.app)
    if toast:
        top.pack_start(app_glyph(n),False,False,0)
        top.pack_start(text(n.app,"env-notice-app"),True,True,0)
    else:
        top.pack_start(title,True,True,0)

    stamp=text(relative_time(n.timestamp),"env-notice-time")
    stamp.set_tooltip_text(n.timestamp.strftime("%d/%m/%Y · %H:%M:%S"))
    close=styled(Gtk.Button(), "env-notice-close")
    if not toast:
        menu = Gtk.Menu()
        copy = Gtk.MenuItem(label="Copiar texto")
        copy.connect("activate", lambda *_: Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(
            "\n".join(x for x in (n.title or n.app, n.body) if x), -1))
        menu.append(copy)
        delete = Gtk.MenuItem(label="Eliminar del historial")
        delete.connect("activate", lambda *_: notifications.close(n.id, remove=True))
        menu.append(delete)
        menu.show_all()
        more=styled(Gtk.MenuButton(), "env-notice-close")
        more.add(icon("view-more-symbolic",16))
        more.set_popup(menu)
        more.set_tooltip_text("Opciones de la notificación")
        top.pack_end(more,False,False,0)
    close.add(icon("window-close-symbolic",14))
    close.set_tooltip_text("Cerrar aviso" if toast else "Eliminar del historial")
    close.connect("clicked",lambda *_:notifications.close(n.id, remove=not toast))
    if toast:
        top.pack_end(close,False,False,0)
    else:
        close.destroy()
    top.pack_end(stamp,False,False,0)
    card.pack_start(top,False,False,0)

    body=Gtk.Box(spacing=8)
    if n.image:
        try:
            w,h,stride,alpha,data=n.image
            pix=GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(data),GdkPixbuf.Colorspace.RGB,
                                              alpha,8,w,h,stride)
            factor=min(1,NOTIFICATION_IMAGE_SIZE/max(w,h))
            preview=pix.scale_simple(max(1,round(w*factor)),max(1,round(h*factor)),
                                     GdkPixbuf.InterpType.BILINEAR)
            body.pack_start(Gtk.Image.new_from_pixbuf(preview),False,False,0)
        except Exception:
            pass
    col=Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
    if toast:
        col.pack_start(title,False,False,0)
    if n.body:
        content=text(n.body,"env-notice-body",3 if toast else 5)
        content.set_tooltip_text(n.body)
        col.pack_start(content,False,False,0)
    if col.get_children():
        body.pack_start(col,True,True,0)
    if body.get_children():
        card.pack_start(body,False,False,0)
    if n.active and notifications.owned and n.actions:
        # Keep actions visible only while the original protocol ID is valid.
        actions=Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        for key,caption in n.actions:
            button=styled(Gtk.Button(label=caption or "Abrir"),"env-notice-action")
            button.connect("clicked",lambda *_,k=key:notifications.action(n.id,k))
            actions.pack_start(button,False,False,0)
        card.pack_start(actions,False,False,0)
    if toast:
        wrapper=Gtk.EventBox(visible_window=False)
        wrapper.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        wrapper.add(card)
        def enter(_,event):
            if event.detail != Gdk.NotifyType.INFERIOR:
                notifications.pause(n)
            return False
        def leave(_,event):
            if event.detail != Gdk.NotifyType.INFERIOR:
                notifications.resume(n)
            return False
        wrapper.connect("enter-notify-event",enter)
        wrapper.connect("leave-notify-event",leave)
        wrapper.connect("unmap",lambda *_:notifications.resume(n))
        wrapper.connect("destroy",lambda *_:notifications.resume(n))
        return wrapper
    return card


class EnvNoti(Window):
    def __init__(self, **kwargs):
        super().__init__(margin="8px 12px 0px 0px",name="notification-window",title="envshell",
                         layer="top",anchor="top right",exclusivity="none",
                         keyboard_mode="none",visible=False,**kwargs)
        GtkLayerShell.set_namespace(self,"envshell-notifications")
        self.stack=Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        self.children=self.stack
        self._visible=[]
        self._rows={}
        notifications.connect("received",self._received)
        notifications.connect("changed",self._sync)
        envshell_service.connect("dont-disturb-changed",self._sync)
        game_handler=game_state.connect("changed",self._sync)
        self.connect("destroy",lambda *_:game_state.disconnect(game_handler))
        self.connect("destroy",lambda *_:notifications.stop())
        notifications.start()

    def _received(self, _, nid):
        if not notifications.owned or envshell_service.dont_disturb or notifications.center_visible:
            return
        notice=notifications.records.get(nid)
        if not notifications.toast_allowed(notice) or (game_state.quiet and not notice.urgent):
            return
        self._visible=[x for x in self._visible if x != nid]
        self._visible.insert(0,nid)
        self._visible=self._visible[:3]

    def _sync(self,*_):
        if not notifications.owned or envshell_service.dont_disturb or notifications.center_visible:
            self._visible=[]
        self._visible=[nid for nid in self._visible
                       if nid in notifications.records and notifications.records[nid].active
                       and notifications.toast_allowed(notifications.records[nid])
                       and (not game_state.quiet or notifications.records[nid].urgent)]
        for nid,(record,row) in list(self._rows.items()):
            if nid not in self._visible or notifications.records.get(nid) is not record:
                row.destroy()
                self._rows.pop(nid,None)
        for index,nid in enumerate(self._visible):
            if nid not in self._rows:
                record=notifications.records[nid]
                row=notice_card(record,toast=True)
                self.stack.pack_start(row,False,False,0)
                self._rows[nid]=(record,row)
            self.stack.reorder_child(self._rows[nid][1],index)
        if self._visible:
            self.stack.show_all()
            self.set_visible(True)
        else:
            self.set_visible(False)
