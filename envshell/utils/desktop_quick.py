"""Compact controls using the same GTK style classes as the existing panel."""
import threading
from gi.repository import Gtk, GLib
from utils import desktop_night as night
from utils.desktop_capture import capture_state, call_panel

class DesktopQuick:
    def __init__(self, owner, tile, style, box, set_state):
        self.dead=False; self.busy=False; self.set_state=set_state
        self.widget=style(box(spacing=2,homogeneous=True),"cc-group")
        self.night,_,self.night_label=tile("weather-clear-night-symbolic","Luz nocturna","Desactivada",self.toggle)
        self.capture,_,self.capture_label=tile("media-record-symbolic","Grabación","Lista",lambda *_:call_panel("ToggleRecording"))
        self.widget.pack_start(self.night,True,True,0); self.widget.pack_start(self.capture,True,True,0)
        self.handler=capture_state.connect("changed",self.refresh_record)
        owner.connect("destroy",self.destroy)
        self.refresh()
    def destroy(self,*_):
        self.dead=True; capture_state.disconnect(self.handler)
    def refresh_record(self,*_):
        s=capture_state.status
        self.capture_label.set_text({"idle":"Iniciar","starting":"Preparando…","recording":"Detener","stopping":"Finalizando…"}[s])
        self.set_state(self.capture,capture_state.active)
        self.capture.set_sensitive(s!="stopping")
    def refresh(self,*_):
        if self.dead: return False
        self.refresh_record()
        try:
            p=night.read(); warm=night.is_warm(p)
            self.night_label.set_text("Programada" if p["mode"]=="auto" else "Activada" if warm else "Desactivada")
            self.set_state(self.night,warm); self.night.set_sensitive(not self.busy)
        except Exception:
            self.night_label.set_text("Config. externa"); self.night.set_sensitive(False)
        return False
    def toggle(self,*_):
        if self.busy:return
        self.busy=True; self.night.set_sensitive(False)
        def worker():
            try: night.toggle(); error=None
            except Exception as exc: error=str(exc)
            GLib.idle_add(self.done,error)
        threading.Thread(target=worker,daemon=True).start()
    def done(self,error):
        self.busy=False
        if self.dead:return False
        self.refresh()
        if error: self.night_label.set_text("No disponible"); self.night.set_tooltip_text(error)
        return False
