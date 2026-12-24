# Modified for the independent Rafruwu EnvShell adaptation (2026). See repository NOTICE and CREDITS.md; original notices retained.
"""Compact, grouped notification history for the current EnvShell session."""
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import GLib, Gtk, GtkLayerShell
from fabric.widgets.wayland import WaylandWindow as Window
from config.c import c
from utils.roam import envshell_service
from .notification_store import notifications
from utils.envgame_bus import game_state
from .envnoti import notice_card, styled, text, icon, app_glyph, NOTIFICATION_WIDTH


def group_records(history):
    groups = {}
    for notice in history:
        groups.setdefault(notice.app, []).append(notice)
    return groups


class EnvNotiCenter(Window):
    def __init__(self, **kwargs):
        side = c.get_rule("Notifications.Center.position")
        if side not in ("left", "right"):
            side = "right"
        super().__init__(layer="top", anchor=f"top {side}", title="envshell",
                         exclusivity="none", margin="8px 12px 0px 12px",
                         name="env-noti-center", keyboard_mode="on-demand",
                         visible=False, **kwargs)
        GtkLayerShell.set_namespace(self, "envshell-notification-center")
        self.surface = styled(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10), "env-noti-surface")
        self.surface.set_size_request(NOTIFICATION_WIDTH, -1)
        self._expanded = set()
        self._is_open = False
        self._scroll_idle = 0
        self._last_render = None
        header = Gtk.Box(spacing=8)
        heading = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        heading.pack_start(text("Notificaciones", "env-noti-heading"), False, False, 0)
        self.count = text("", "env-notice-time")
        heading.pack_start(self.count, False, False, 0)
        header.pack_start(heading, True, True, 0)
        self.clear = styled(Gtk.Button(label="Limpiar todo"), "env-notice-action")
        self.clear.set_valign(Gtk.Align.CENTER)
        self.clear.set_tooltip_text("Borrar el historial de EnvShell")
        self.clear.connect("clicked", lambda *_: notifications.clear())
        header.pack_end(self.clear, False, False, 0)
        self.surface.pack_start(header, False, False, 0)

        focus = styled(Gtk.Box(spacing=10), "env-noti-focus")
        focus.pack_start(icon("weather-clear-night-symbolic", 20), False, False, 0)
        focus_labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        focus_labels.pack_start(text("No molestar", "env-notice-title"), False, False, 0)
        self.focus_state = text("", "env-notice-time")
        focus_labels.pack_start(self.focus_state, False, False, 0)
        focus.pack_start(focus_labels, True, True, 0)
        self.dnd = Gtk.Switch()
        self.dnd.set_valign(Gtk.Align.CENTER)
        self.dnd.connect("notify::active", self.toggle_dnd)
        focus.pack_end(self.dnd, False, False, 0)
        self.surface.pack_start(focus, False, False, 0)
        self.unmute=styled(Gtk.Button(label="Reactivar avisos de aplicaciones"), "env-notice-action")
        self.unmute.set_no_show_all(True)
        self.unmute.connect("clicked",lambda *_:notifications.unmute_all())
        self.surface.pack_start(self.unmute,False,False,0)

        self.empty = styled(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8), "env-noti-empty")
        self.empty.set_no_show_all(True)
        self.empty.pack_start(icon("preferences-system-notifications-symbolic", 32), False, False, 0)
        self.status = Gtk.Label(label="", wrap=True, justify=Gtk.Justification.CENTER)
        self.status.set_max_width_chars(32)
        self.empty.pack_start(styled(self.status, "env-notice-body"), False, False, 0)
        self.surface.pack_start(self.empty, False, False, 0)

        self.history = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroll.set_propagate_natural_height(True)
        self.scroll.set_max_content_height(580)
        self.scroll.add(self.history)
        self.surface.pack_start(self.scroll, True, True, 0)
        self.children = self.surface
        notifications.connect("changed", self.refresh)
        envshell_service.connect("dont-disturb-changed", self.refresh)
        game_handler=game_state.connect("changed", self.refresh)
        self.connect("destroy",lambda *_:game_state.disconnect(game_handler))
        self.add_keybinding("Escape", self.hide_center)
        self.connect("destroy", self._cancel_scroll)

    def _init_mousecapture(self, parent):
        self._mousecapture_parent = parent

    def hide_center(self, *_):
        parent = getattr(self, "_mousecapture_parent", None)
        if parent and parent.is_visible():
            parent.toggle_mousecapture()
        else:
            self._set_mousecapture(False)

    def _set_mousecapture(self, visible):
        self.keyboard_mode = "exclusive" if visible else "none"
        self.pass_through = not visible
        self._is_open = bool(visible)
        notifications.center_visible = self._is_open
        if visible:
            notifications.mark_read()
            self._last_render=None
            self.surface.show_all()
            self.set_visible(True)
            self.scroll.get_vadjustment().set_value(0)
            self.refresh()
        else:
            self._cancel_scroll()
            self.set_visible(False)
        notifications.emit("changed")

    def toggle_dnd(self, switch, *_):
        active = switch.get_active()
        if bool(envshell_service.dont_disturb) != active:
            envshell_service.dont_disturb = active

    def _toggle_group(self, app):
        if app in self._expanded:
            self._expanded.remove(app)
        else:
            self._expanded.add(app)
        self.refresh()

    def _clear_group(self, app):
        for n in list(notifications.history):
            if n.app == app:
                notifications.close(n.id, remove=True, emit=False)
        notifications.emit("changed")

    def _group(self, app, entries):
        group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        head = styled(Gtk.Box(spacing=7), "env-noti-group-head")
        head.pack_start(app_glyph(entries[0], 17), False, False, 0)
        head.pack_start(text(app, "env-notice-group"), True, True, 0)
        head.pack_start(text(str(len(entries)), "env-noti-group-count"), False, False, 0)
        menu = Gtk.Menu()
        muted = app in notifications.muted_apps
        mute = Gtk.MenuItem(label="Reactivar avisos" if muted else "Silenciar avisos durante esta sesión")
        mute.connect("activate", lambda *_: notifications.toggle_app_mute(app))
        menu.append(mute)
        clear = Gtk.MenuItem(label="Limpiar grupo")
        clear.connect("activate", lambda *_: self._clear_group(app))
        menu.append(clear)
        menu.show_all()
        more = styled(Gtk.MenuButton(), "env-notice-close")
        more.add(icon("view-more-symbolic", 16))
        more.set_popup(menu)
        more.set_tooltip_text("Opciones de " + app)
        if muted:
            glyph=icon("audio-volume-muted-symbolic",15)
            glyph.set_tooltip_text("Avisos silenciados por esta sesión; el historial sigue activo.")
            head.pack_end(glyph,False,False,0)
        head.pack_end(more, False, False, 0)
        group.pack_start(head, False, False, 0)
        expanded = app in self._expanded
        for n in entries if expanded else entries[:1]:
            group.pack_start(notice_card(n), False, False, 0)
        if len(entries) > 1:
            label = ("Mostrar menos" if expanded else
                     f"Mostrar {len(entries)-1} más")
            toggle = styled(Gtk.Button(label=label), "env-noti-group-toggle")
            toggle.connect("clicked", lambda *_: self._toggle_group(app))
            group.pack_start(toggle, False, False, 0)
        return group

    def refresh(self, *_):
        if not self._is_open:
            return
        active = bool(envshell_service.dont_disturb)
        if self.dnd.get_active() != active:
            self.dnd.set_active(active)
        self.focus_state.set_text("Activado" if active else "EnvGame · temporal" if game_state.quiet else "Desactivado")
        self.dnd.set_tooltip_text("Preferencia manual; EnvGame silencia avisos normales temporalmente.")
        records = notifications.history
        count = len(records)
        self.count.set_text(f"{count} notificación" if count == 1 else f"{count} notificaciones")
        self.clear.set_sensitive(bool(records))
        self.unmute.set_visible(bool(notifications.muted_apps))
        if not notifications.owned or not records:
            self.status.set_text("Otro servicio gestiona las notificaciones." if not notifications.owned
                                 else "Estás al día")
            self.empty.show()
            for child in self.empty.get_children():
                child.show()
            self.scroll.hide()
        else:
            self.empty.hide()
            self.scroll.show()

        # Preserve the scroll position when a notification expires or changes.
        previous = self.scroll.get_vadjustment().get_value()
        groups = group_records(records)
        self._expanded.intersection_update(groups)
        signature=(tuple((n.id,id(n),n.active) for n in records),
                   frozenset(self._expanded),frozenset(notifications.muted_apps),notifications.owned)
        if signature == self._last_render:
            return
        self._last_render=signature
        for row in self.history.get_children():
            row.destroy()
        for app, entries in groups.items():
            self.history.pack_start(self._group(app, entries), False, False, 0)
        self.history.show_all()
        if self._scroll_idle:
            GLib.source_remove(self._scroll_idle)
        self._scroll_idle = GLib.idle_add(self._restore_scroll, previous)

    def _cancel_scroll(self, *_):
        if self._scroll_idle:
            GLib.source_remove(self._scroll_idle)
            self._scroll_idle = 0

    def _restore_scroll(self, value):
        self._scroll_idle = 0
        if self._is_open:
            adjustment = self.scroll.get_vadjustment()
            adjustment.set_value(max(0, min(value, adjustment.get_upper() - adjustment.get_page_size())))
        return False
