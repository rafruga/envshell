"""New desktop preferences integrated with EnvSettings' existing rows and cards."""
import json
from pathlib import Path
import subprocess
import sys
import threading
from gi.repository import Gtk, GLib
from utils import envdisplay as display
from utils import desktop_night as night
from utils.desktop_capture import capture_prefs, save_capture, output_folder, call_panel

ROOT=Path(__file__).resolve().parents[1]

def label(text):
    w=Gtk.Label(label=text,xalign=0); w.set_line_wrap(True)
    w.get_style_context().add_class("muted")
    return w

def combo(entries):
    c=Gtk.ComboBoxText()
    for key,caption in entries: c.append(str(key),caption)
    if entries: c.set_active(0)
    return c

def spin(value,low,high,step,digits=0):
    w=Gtk.SpinButton(adjustment=Gtk.Adjustment(value=value,lower=low,upper=high,
                    step_increment=step,page_increment=step*5,page_size=0),digits=digits)
    w.set_numeric(True); return w

def button(text, fn):
    b=Gtk.Button(label=text); b.connect("clicked",fn); return b

def async_job(work, done):
    def worker():
        try: result=work(); error=None
        except Exception as exc: result=None; error=str(exc)
        GLib.idle_add(done,result,error)
    threading.Thread(target=worker,daemon=True).start()

class DisplayControls:
    def __init__(self,win,page):
        self.win=win; self.dead=False; self.devices={}; self.proc=None; self.dialog=None
        g=win.group(page,"EnvDisplay")
        self.output=Gtk.ComboBoxText(); self.mode=Gtk.ComboBoxText()
        self.scale=spin(1,.5,4,.05,2); self.orientation=combo([(x,{"normal":"Horizontal","90":"90°","180":"180°","270":"270°"}.get(x,x)) for x in display.TRANSFORMS])
        self.x=spin(0,-16000,16000,10); self.y=spin(0,-16000,16000,10)
        position=Gtk.Box(spacing=6); position.pack_start(self.x,False,False,0); position.pack_start(self.y,False,False,0)
        win.row(g,"Pantalla","Seleccioná una salida activa.",self.output)
        win.row(g,"Resolución y frecuencia","Solo modos anunciados por el monitor.",self.mode)
        win.row(g,"Escala","100% = 1,00",self.scale)
        win.row(g,"Orientación","Rotación de la imagen.",self.orientation)
        win.row(g,"Posición X / Y","Coordenadas para múltiples pantallas.",position)
        actions=Gtk.Box(spacing=6)
        self.refresh_button=button("Actualizar",lambda *_:self.refresh())
        self.test_button=button("Probar cambios",self.test); self.test_button.set_sensitive(False)
        actions.pack_start(self.refresh_button,False,False,0); actions.pack_start(self.test_button,False,False,0)
        self.status=label("Consultando pantallas…")
        win.row(g,"Confirmación segura","Los cambios se revierten en 20 segundos si no confirmás.",actions)
        g.pack_start(self.status,False,False,10)
        self.output.connect("changed",self.select_output)
        win.connect("destroy",self.destroy)
        self.refresh()
    def destroy(self,*_):
        self.dead=True
        if self.proc and self.proc.stdin:
            try: self.proc.stdin.close()
            except OSError: pass
    def refresh(self):
        if self.proc: return
        self.refresh_button.set_sensitive(False); self.test_button.set_sensitive(False)
        async_job(display.outputs,self.loaded)
    def loaded(self,devices,error):
        if self.dead: return False
        self.refresh_button.set_sensitive(True); self.output.remove_all()
        self.devices={d["name"]:d for d in (devices or [])}
        for d in self.devices.values(): self.output.append(d["name"],d["name"])
        if self.devices:
            self.output.set_active(0); self.status.set_text("Seleccioná los parámetros y probalos.")
        else: self.status.set_text(error or "No se encontraron salidas activas.")
        return False
    def select_output(self,*_):
        d=self.devices.get(self.output.get_active_id()); self.mode.remove_all()
        if not d: self.test_button.set_sensitive(False); return
        for m in d["modes"]: self.mode.append(m,m.removesuffix("Hz")+" Hz")
        self.mode.set_active_id(d["mode"]); self.scale.set_value(d["scale"])
        self.orientation.set_active_id(d["transform"]); self.x.set_value(d["position"][0]); self.y.set_value(d["position"][1])
        self.test_button.set_sensitive(not self.proc)
    def test(self,*_):
        d=self.devices.get(self.output.get_active_id())
        if not d or self.proc: return
        request=display.snapshot(d)|{"mode":self.mode.get_active_id(),"scale":self.scale.get_value(),
                  "transform":self.orientation.get_active_id(),"position":[self.x.get_value_as_int(),self.y.get_value_as_int()]}
        try:
            self.proc=subprocess.Popen([sys.executable,"-m","utils.envdisplay","--test"],cwd=ROOT,
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1,start_new_session=True)
            proc=self.proc; proc.stdin.write(json.dumps(request)+"\n"); proc.stdin.flush()
        except OSError as exc:
            self.proc=None; self.status.set_text(str(exc)); return
        self.test_button.set_sensitive(False); self.refresh_button.set_sensitive(False)
        self.status.set_text("Aplicando modo de prueba…")
        def worker():
            last=None
            for line in proc.stdout:
                try: last=json.loads(line)
                except ValueError: continue
                if last.get("status")=="testing": GLib.idle_add(self.confirm,proc,last["message"])
            proc.wait()
            GLib.idle_add(self.finished,proc,last or {"message":"No se pudo completar la prueba."})
        threading.Thread(target=worker,daemon=True).start()
    def confirm(self,proc,message):
        if self.dead or self.proc!=proc or proc.poll() is not None: return False
        d=Gtk.MessageDialog(transient_for=self.win,modal=True,destroy_with_parent=True,
             message_type=Gtk.MessageType.QUESTION,buttons=Gtk.ButtonsType.NONE,text="¿Conservar esta configuración?")
        d.format_secondary_text(message)
        d.add_button("Restaurar",Gtk.ResponseType.CANCEL); d.add_button("Conservar",Gtk.ResponseType.ACCEPT)
        self.dialog=d
        def respond(dialog,response):
            if self.dialog is not dialog: return
            self.dialog=None
            try:
                proc.stdin.write("keep\n" if response==Gtk.ResponseType.ACCEPT else "revert\n"); proc.stdin.flush(); proc.stdin.close()
            except (OSError,ValueError): pass
            dialog.destroy()
        d.connect("response",respond); d.show_all()
        return False
    def finished(self,proc,result):
        if self.proc!=proc: return False
        if proc.stdin and not proc.stdin.closed: proc.stdin.close()
        if self.dialog:
            d=self.dialog; self.dialog=None; d.destroy()
        self.proc=None
        if self.dead: return False
        self.status.set_text(result["message"])
        self.refresh_button.set_sensitive(True); self.test_button.set_sensitive(True)
        # Refresh options but keep the explicit confirmation / error in the status.
        message=result["message"]
        def loaded(devices,error):
            self.loaded(devices,error)
            if not self.dead: self.status.set_text(message if not error else message+" · "+error)
            return False
        async_job(display.outputs,loaded)
        return False

def build_display_controls(win,page):
    win._display_controls=DisplayControls(win,page)
    g=win.group(page,"Luz nocturna")
    try: profile=night.read(); error=None
    except Exception as exc: profile=night.DEFAULT.copy(); error=str(exc)
    mode=combo([("off","Desactivada"),("on","Siempre"),("auto","Programada")]); mode.set_active_id(profile["mode"])
    temp=spin(profile["temperature"],2500,6000,100)
    start=Gtk.Entry(); start.set_text(profile["start"]); start.set_width_chars(6)
    end=Gtk.Entry(); end.set_text(profile["end"]); end.set_width_chars(6)
    win.row(g,"Modo","Filtro de temperatura mediante Hyprsunset.",mode)
    win.row(g,"Temperatura (K)","Menor valor = tono más cálido.",temp)
    win.row(g,"Encender a las","Formato 24 horas.",start)
    win.row(g,"Apagar a las","Formato 24 horas.",end)
    status=label(error or "Los horarios son locales; brillo del monitor intacto.")
    def done(_,err):
        if not win.get_visible() and not win.get_realized(): return False
        apply.set_sensitive(True); status.set_text(err or "Preferencia aplicada.")
        return False
    def save(*_):
        apply.set_sensitive(False)
        p={"mode":mode.get_active_id(),"temperature":temp.get_value_as_int(),"start":start.get_text(),"end":end.get_text()}
        async_job(lambda:night.apply(p),done)
    apply=button("Aplicar",save); apply.set_sensitive(error is None)
    win.row(g,"Aplicar luz nocturna","Se programa mediante el servicio nativo.",apply)
    g.pack_start(status,False,False,10)

def build_capture_page(win):
    p=win.page("capture","EnvCapture","Grabaciones locales y capturas de pantalla.")
    g=win.group(p,"Grabación de pantalla")
    try: saved=capture_prefs(); error=None
    except Exception as exc: saved=capture_prefs({}); error=str(exc)
    mode=combo([("region","Región"),("monitor","Monitor activo"),("window","Seleccionar ventana")]); mode.set_active_id(saved["mode"])
    audio=combo([("none","Sin audio"),("desktop","Sonido del sistema"),("mic","Micrófono")]); audio.set_active_id(saved["audio"])
    fps=combo([("30","30 FPS"),("60","60 FPS")]); fps.set_active_id(str(saved["fps"]))
    win.row(g,"Área","La ventana se graba como región fija.",mode)
    win.row(g,"Audio","Una fuente por grabación; sin audio por defecto.",audio)
    win.row(g,"Frecuencia","30 FPS recomendado para menor carga.",fps)
    status=label(error or "Podés detener la grabación desde el centro de control.")
    def persist():
        save_capture({"mode":mode.get_active_id(),"audio":audio.get_active_id(),"fps":int(fps.get_active_id())})
    def save(*_):
        try: persist(); status.set_text("Preferencias guardadas.")
        except Exception as exc: status.set_text(str(exc))
    def start(*_):
        try: persist()
        except Exception as exc: status.set_text(str(exc)); return
        win.hide(); call_panel("StartRecording")
    controls=Gtk.Box(spacing=6); controls.pack_start(button("Iniciar",start),False,False,0); controls.pack_start(button("Detener",lambda *_:call_panel("StopRecording")),False,False,0)
    win.row(g,"Grabar","Indicador y tiempo transcurrido en el notch.",controls)
    win.row(g,"Preferencias","Para el acceso rápido del centro de control.",button("Guardar",save))
    g.pack_start(status,False,False,10)
    g=win.group(p,"Capturas y archivos")
    win.button(g,"Captura de región","Guardar PNG y copiar al portapapeles.","Capturar",lambda *_:(win.hide(),call_panel("ScreenshotRegion")))
    win.button(g,"Captura completa","Utiliza la captura existente de EnvShell.","Capturar",lambda *_:(win.hide(),call_panel("ScreenshotFullscreen")))
    def open_folder(*_):
        try:
            f=output_folder(); f.mkdir(parents=True,exist_ok=True); win.open_uri(f.as_uri())
        except OSError as exc: status.set_text(str(exc))
    win.button(g,"Grabaciones","Archivos MKV locales.","Abrir carpeta",open_folder)
