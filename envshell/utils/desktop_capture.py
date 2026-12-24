"""wf-recorder controller. The recorder is a transient service bound to Panel."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
import uuid
from datetime import datetime
from gi.repository import GObject, GLib
from loguru import logger
from utils.envdisplay import atomic_json, config_dir
from utils.screenshots import GEOMETRY, notify

DEFAULT={"mode":"region","audio":"none","fps":30}
def capture_prefs(v=None):
    if v is None:
        p=config_dir()/"capture.json"
        v=json.loads(p.read_text()) if p.exists() else {}
    if not isinstance(v,dict): raise ValueError("Preferencia de grabación inválida.")
    r=DEFAULT|v
    if r["mode"] not in ("region","monitor","window") or r["audio"] not in ("none","desktop","mic") or type(r["fps"])!=int or r["fps"] not in (30,60):
        raise ValueError("Preferencia de grabación inválida.")
    return {k:r[k] for k in DEFAULT}
def save_capture(v): atomic_json(config_dir()/"capture.json",capture_prefs(v))
def output_folder():
    try:
        raw=subprocess.check_output(["xdg-user-dir","VIDEOS"],timeout=2,text=True).strip()
        p=Path(raw)
        if p.is_absolute() and p!=Path.home(): return p/"EnvCapture"
    except (OSError,subprocess.SubprocessError): pass
    return Path.home()/"Videos/EnvCapture"
def query(args): return subprocess.check_output(args,text=True,timeout=4,stderr=subprocess.DEVNULL).strip()

class CaptureState(GObject.Object):
    __gsignals__={"changed":(GObject.SignalFlags.RUN_FIRST,None,())}
    def __init__(self):
        super().__init__(); self.status="idle"; self.started=0.0
    @property
    def active(self): return self.status!="idle"
    def set(self,status):
        self.status=status
        if status=="recording": self.started=time.monotonic()
        self.emit("changed")
        return False
capture_state=CaptureState()

class RecordingService:
    def __init__(self):
        self.lock=threading.Lock(); self.busy=False; self.cancel=threading.Event()
        self.selector=None; self.unit=None; self.closed=False
    def start(self):
        if self.closed: raise RuntimeError("Panel finalizando.")
        if not all(shutil.which(x) for x in ("wf-recorder","slurp","systemd-run","ffprobe")):
            raise RuntimeError("Instalá wf-recorder, slurp y ffmpeg.")
        prefs=capture_prefs()
        with self.lock:
            if self.busy: return False
            self.busy=True; self.cancel.clear()
        capture_state.set("starting")
        threading.Thread(target=self._worker,args=(prefs,),daemon=True).start()
        return True
    def toggle(self):
        if self.busy: self.stop_recording()
        else: self.start()
    def stop_recording(self):
        if not self.busy: return
        self.cancel.set()
        capture_state.set("stopping")
        with self.lock:
            selector=self.selector; unit=self.unit
            if selector and selector.poll() is None:
                try: selector.terminate()
                except OSError: pass
        if unit: threading.Thread(target=self._stop_unit,args=(unit,),daemon=True).start()
    def stop(self):
        self.closed=True
        self.stop_recording()
    @staticmethod
    def _stop_unit(unit):
        try: subprocess.run(["systemctl","--user","stop",unit],timeout=22,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        except (OSError,subprocess.SubprocessError): pass
    def _geometry(self,prefs,monitors):
        if prefs["mode"]=="monitor":
            focused=next((m for m in monitors if m.get("focused")),monitors[0])
            name=str(focused["name"])
            if not re.fullmatch(r"[A-Za-z0-9_.-]+",name): raise ValueError("Salida inválida")
            return ["-o",name]
        command=["slurp","-d","-b","#00000055","-c","#ffffffe0","-w","2"]
        data=None
        if prefs["mode"]=="window":
            visible={m.get("activeWorkspace",{}).get("id") for m in monitors}
            visible|={m.get("specialWorkspace",{}).get("id") for m in monitors if m.get("specialWorkspace",{}).get("id")}
            rects=[]
            for c in json.loads(query(["hyprctl","-j","clients"])):
                if not c.get("mapped") or c.get("hidden") or c.get("workspace",{}).get("id") not in visible: continue
                x,y=c["at"]; w,h=c["size"]
                geometry=f"{x},{y} {w}x{h}"
                if GEOMETRY.fullmatch(geometry): rects.append(geometry)
            if not rects: raise RuntimeError("No hay ventanas visibles.")
            command+=["-r"]; data="\n".join(rects)+"\n"
        with self.lock:
            if self.cancel.is_set(): return None
            self.selector=subprocess.Popen(command,stdin=subprocess.PIPE if data else subprocess.DEVNULL,
                    stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
            selector=self.selector
        try: raw,_=selector.communicate(data,timeout=120)
        except subprocess.TimeoutExpired:
            selector.kill(); selector.communicate(); return None
        finally:
            with self.lock: self.selector=None
        geometry=raw.strip()
        if selector.returncode!=0 or not GEOMETRY.fullmatch(geometry): return None
        match=re.fullmatch(r"(-?\d+),(-?\d+) (\d+)x(\d+)",geometry)
        x,y,w,h=map(int,match.groups()); w-=w%2; h-=h%2
        if w<2 or h<2: return None
        return ["-g",f"{x},{y} {w}x{h}"]
    def _worker(self,prefs):
        unit=None; path=None; runner=None; requested=False
        try:
            time.sleep(.3)
            monitors=json.loads(query(["hyprctl","-j","monitors"]))
            if not monitors: raise RuntimeError("No hay monitores activos.")
            selection=self._geometry(prefs,monitors)
            if selection is None or self.cancel.is_set(): return
            audio=[]
            if prefs["audio"]!="none":
                source=(query(["pactl","get-default-sink"])+".monitor" if prefs["audio"]=="desktop"
                        else query(["pactl","get-default-source"]))
                available={line.split()[1] for line in query(["pactl","list","short","sources"]).splitlines() if len(line.split())>1}
                if source not in available or (prefs["audio"]=="mic" and source.endswith(".monitor")):
                    raise RuntimeError("Fuente de audio solicitada no disponible.")
                audio=["--audio="+source]
            folder=output_folder(); folder.mkdir(parents=True,exist_ok=True)
            path=folder/(datetime.now().strftime("Grabacion-%Y%m%d-%H%M%S-")+uuid.uuid4().hex[:8]+".mkv")
            unit="envshell-capture-"+uuid.uuid4().hex+".service"
            cmd=["systemd-run","--user","--quiet","--wait","--collect","--unit="+unit,
                 "--property=BindsTo=envshell-panel.service","--property=After=envshell-panel.service",
                 "--property=KillSignal=SIGINT","--property=TimeoutStopSec=15s","--property=Restart=no",
                 "--property=Type=exec","--property=Slice=app.slice"]
            for key in ("WAYLAND_DISPLAY","XDG_RUNTIME_DIR","PULSE_SERVER","PIPEWIRE_REMOTE","HYPRLAND_INSTANCE_SIGNATURE"):
                if key in os.environ: cmd+=["--setenv="+key+"="+os.environ[key]]
            cmd+=["--","wf-recorder",*selection,*audio,"-r",str(prefs["fps"]),"-c","libx264","-p","preset=ultrafast","-f",str(path)]
            with self.lock:
                if self.cancel.is_set(): return
                self.unit=unit
                runner=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            # Until ActiveState is confirmed, keep the indicator in preparation mode.
            deadline=time.monotonic()+10
            while runner.poll() is None and time.monotonic()<deadline:
                if self.cancel.is_set(): self._stop_unit(unit); break
                p=subprocess.run(["systemctl","--user","is-active","--quiet",unit],timeout=3)
                if p.returncode==0:
                    requested=True
                    GLib.idle_add(self._publish_started)
                    break
                time.sleep(.25)
            if not requested and not self.cancel.is_set() and runner.poll() is None:
                self._stop_unit(unit); raise RuntimeError("No se pudo iniciar el grabador.")
            # Do not wait unbounded after a failed stop racing service creation.
            while runner.poll() is None:
                if self.cancel.wait(.5):
                    self._stop_unit(unit)
                    time.sleep(.5)
            if path.exists() and path.stat().st_size>0:
                probe=subprocess.run(["ffprobe","-v","error","-select_streams","v:0","-show_entries","stream=codec_name","-of","csv=p=0",str(path)],
                    capture_output=True,text=True,timeout=8)
                if probe.returncode==0 and probe.stdout.strip():
                    notify("Grabación guardada",path.name)
                else: notify("Grabación incompleta",path.name+" · archivo conservado")
            elif requested or not self.cancel.is_set():
                raise RuntimeError("No se generó el vídeo; revisá el journal del servicio.")
        except (OSError,ValueError,RuntimeError,KeyError,subprocess.SubprocessError) as exc:
            logger.warning("[EnvCapture] {}",str(exc))
            if not self.closed: notify("EnvCapture",str(exc)[:180])
        finally:
            if runner and runner.poll() is None and unit: self._stop_unit(unit)
            with self.lock: self.unit=None; self.busy=False
            GLib.idle_add(self._publish_idle)
    def _publish_started(self):
        if self.busy and not self.cancel.is_set(): capture_state.set("recording")
        return False
    def _publish_idle(self):
        if not self.busy: capture_state.set("idle")
        return False

def call_panel(method):
    if method not in {"StartRecording","StopRecording","ToggleRecording","ScreenshotRegion","ScreenshotFullscreen"}:
        raise ValueError("Acción desconocida.")
    def worker():
        try:
            subprocess.run(["busctl","--user","--timeout=3s","call","org.envshell.Panel","/org/envshell/Panel","org.envshell.Panel",method],check=True,timeout=5,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        except (OSError,subprocess.SubprocessError): notify("EnvCapture","Panel de EnvShell no disponible.")
    threading.Thread(target=worker,daemon=True).start()
