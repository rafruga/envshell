"""Session-only controller and fail-open D-Bus subscribers."""
import json
import subprocess
import threading
from gi.repository import Gio, GLib, GObject
from loguru import logger
from utils.envgame_core import State, MODES, policy, read_profile, validate_profile, detect

NAME="org.envshell.Game"
PATH="/org/envshell/Game"
SIGNATURE="(sbbbbss)"
XML=f"""<node><interface name="{NAME}">
<property name="State" type="{SIGNATURE}" access="read"/>
<method name="SetMode"><arg name="mode" type="s" direction="in"/></method>
<method name="Reload"/>
</interface></node>"""

class LocalState(GObject.Object):
    __gsignals__={"changed":(GObject.SignalFlags.RUN_FIRST,None,())}
    def __init__(self):
        super().__init__()
        self.state=State()
    def update(self,state):
        if state!=self.state:
            self.state=state
            self.emit("changed")
    @property
    def active(self): return self.state.active
    @property
    def quiet(self): return self.state.quiet
    @property
    def hide_dock(self): return self.state.hide_dock
    @property
    def reduce_motion(self): return self.state.reduce_motion

game_state=LocalState()

def query_match(profile):
    cmd=subprocess.run(["hyprctl","-j","activewindow"],capture_output=True,text=True,
                       timeout=2,check=True)
    return detect(json.loads(cmd.stdout),profile)

class GameController:
    def __init__(self):
        self.profile=validate_profile({})
        self.mode="auto"
        self.match=""
        self.owner=0
        self.registration=0
        self.bus=None
        self.owned=False
        self.closed=False
        self.connection=None
        self.handlers=[]
        self.timer=0
        self.fallback=0
        self.inflight=False
        self.generation=0
        self.pending=False
        self.node=Gio.DBusNodeInfo.new_for_xml(XML)

    def start(self):
        try:
            self.profile=read_profile()
        except (OSError, ValueError):
            # Bad configuration must not unexpectedly suppress the shell.
            self.mode="off"
            logger.warning("[EnvGame] game.json inválido; modo desactivado")
        self.owner=Gio.bus_own_name(Gio.BusType.SESSION,NAME,Gio.BusNameOwnerFlags.DO_NOT_QUEUE,
                                    self._bus_acquired,self._name_acquired,self._name_lost)
        # Reuse Fabric's event socket, not a high-frequency hyprctl poll.
        try:
            from fabric.hyprland.widgets import get_hyprland_connection
            self.connection=get_hyprland_connection()
            for event in ("ready","activewindow","activewindowv2","workspace","focusedmon","closewindow","fullscreen"):
                try:
                    self.handlers.append(self.connection.connect("event::"+event,self._event))
                except (TypeError, ValueError):
                    pass
        except Exception:
            logger.warning("[EnvGame] Eventos Hyprland no disponibles; comprobación periódica")
        self.fallback=GLib.timeout_add_seconds(10,self._fallback)
        return self

    def _event(self,*_):
        # Fabric events can originate outside the GTK thread.
        GLib.idle_add(self._schedule)
    def _schedule(self):
        if self.closed or not self.owned or self.mode!="auto":
            return False
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer=GLib.timeout_add(450,self._refresh)
        return False

    def _fallback(self):
        if self.closed: return False
        if not self.timer:
            self._schedule()
        return True

    def _refresh(self):
        self.timer=0
        if self.closed or not self.owned or self.mode!="auto":
            return False
        if self.inflight:
            self.pending=True
            return False
        self.inflight=True
        gen=self.generation
        # Snapshot immutable inputs so a reload cannot change an ongoing query.
        profile=dict(self.profile)
        def worker():
            try:
                match=query_match(profile)
                failed=False
            except (OSError,ValueError,subprocess.SubprocessError):
                match=""
                failed=True
            GLib.idle_add(self._result,gen,match,failed)
        threading.Thread(target=worker,daemon=True).start()
        return False

    def _result(self,gen,match,failed):
        self.inflight=False
        if self.closed: return False
        if self.owned and self.mode=="auto" and gen==self.generation:
            self.match=match
            self._publish()
        if self.pending and self.owned and self.mode=="auto":
            self.pending=False
            self._schedule()
        return False

    def _publish(self):
        next_state=policy(self.mode,self.match,self.profile) if self.owned else State()
        if next_state==game_state.state: return
        game_state.update(next_state)
        if self.owned and self.bus:
            try:
                self.bus.emit_signal(None,PATH,"org.freedesktop.DBus.Properties",
                    "PropertiesChanged",GLib.Variant("(sa{sv}as)",
                    (NAME,{"State":GLib.Variant(SIGNATURE,next_state.tuple())},[])))
            except GLib.Error:
                pass
        logger.info("[EnvGame] {} · {}", "Activo" if next_state.active else "Inactivo",next_state.mode)

    def _bus_acquired(self,bus,*_):
        if self.closed:return
        self.bus=bus
        self.registration=bus.register_object(PATH,self.node.interfaces[0],
                                               self._method,self._property,None)
    def _name_acquired(self,*_):
        if self.closed:return
        self.owned=bool(self.registration)
        self._publish()
        self._schedule()
    def _name_lost(self,*_):
        self.owned=False
        self.generation+=1
        self.match=""
        self._publish()
    def _property(self,bus,sender,path,interface,prop):
        return GLib.Variant(SIGNATURE,game_state.state.tuple()) if prop=="State" else None
    def _method(self,bus,sender,path,interface,method,params,invocation):
        if not self.owned or self.closed:
            invocation.return_dbus_error(NAME+".Unavailable","EnvGame no disponible")
            return
        try:
            if method=="SetMode":
                mode,=params.unpack()
                if mode not in MODES: raise ValueError("Modo inválido: auto/on/off")
                self.mode=mode
            elif method=="Reload":
                self.profile=read_profile()
            else:
                raise ValueError("Método inválido")
            self.generation+=1
            self.match=""
            self._publish()
            self._schedule()
            invocation.return_value(GLib.Variant("()",()))
        except (OSError,ValueError) as exc:
            invocation.return_dbus_error(NAME+".Config",str(exc))

    def stop(self):
        self.closed=True
        self.owned=False
        self.generation+=1
        for ident in (self.timer,self.fallback):
            if ident:GLib.source_remove(ident)
        self.timer=self.fallback=0
        for ident in self.handlers:
            try:self.connection.disconnect(ident)
            except (TypeError,ValueError):pass
        self.handlers.clear()
        # Panel teardown: do not restart the visualizer or UI timers on exit.
        # Dock clients recover when the D-Bus name disappears.
        game_state.state=State()
        if self.registration and self.bus:
            self.bus.unregister_object(self.registration)
        if self.owner:Gio.bus_unown_name(self.owner)
        self.registration=self.owner=0
        self.bus=None

class GameClient:
    """Read cached properties asynchronously; always reset on owner loss."""
    def __init__(self):
        self.proxy=None
        self.closed=False
        self.handlers=[]
        Gio.DBusProxy.new_for_bus(Gio.BusType.SESSION,Gio.DBusProxyFlags.DO_NOT_AUTO_START,
            None,NAME,PATH,NAME,None,self._ready,None)
    def _ready(self,_obj,result,_data):
        if self.closed:return
        try: self.proxy=Gio.DBusProxy.new_for_bus_finish(result)
        except GLib.Error: return
        self.handlers=[
            self.proxy.connect("g-properties-changed",self._sync),
            self.proxy.connect("notify::g-name-owner",self._sync),
        ]
        self._sync()
    def _sync(self,*_):
        if self.closed:return
        state=State()
        if self.proxy and self.proxy.get_name_owner():
            val=self.proxy.get_cached_property("State")
            if val and val.get_type_string()==SIGNATURE:
                state=State(*val.unpack())
        game_state.update(state)
    def stop(self,*_):
        self.closed=True
        if self.proxy:
            for ident in self.handlers:self.proxy.disconnect(ident)
        self.proxy=None
        self.handlers.clear()
        game_state.update(State())
