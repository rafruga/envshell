"""EnvGame-managed MangoHud profiles and bounded, offline benchmark analysis."""
from dataclasses import dataclass
import csv
import heapq
import json
import math
import os
from pathlib import Path
import shlex
import stat
import tempfile

PRESETS = {"compact": "Compacto", "detail": "Detallado", "benchmark": "Benchmark"}
POSITIONS = {"top-left": "Arriba izquierda", "top-right": "Arriba derecha",
             "bottom-left": "Abajo izquierda", "bottom-right": "Abajo derecha"}
DEFAULTS = {"position":"top-left", "font":18, "opacity":65, "duration":60}
DURATIONS = (30,60,90,120,180)
MARKER = "# EnvGame Performance v1 · "
MAX_FILE = 32*1024*1024
MAX_FRAMES = 300000

def config_root():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home()/".config")/"envshell"/"mangohud"

def logs_root():
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home()/".local/state")/"envshell"/"benchmarks"

def _preset(preset):
    if preset not in PRESETS:
        raise ValueError("Perfil de MangoHud inválido")
    return preset

def config_path(preset):
    return config_root()/(_preset(preset)+".conf")

def log_dir(preset):
    return logs_root()/_preset(preset)

def validate(values):
    if not isinstance(values,dict) or set(values)!=set(DEFAULTS):
        raise ValueError("Preferencias de MangoHud inválidas")
    if not isinstance(values["position"],str) or values["position"] not in POSITIONS:
        raise ValueError("Posición inválida")
    for key,lo,hi in (("font",12,32),("opacity",0,100)):
        if type(values[key]) is not int or not lo<=values[key]<=hi:
            raise ValueError("Tamaño u opacidad inválidos")
    if type(values["duration"]) is not int or values["duration"] not in DURATIONS:
        raise ValueError("Duración inválida")
    return dict(values)

def _safe_path(path):
    if not path.is_absolute() or any(ord(c)<32 or c in "#," for c in str(path)):
        raise ValueError("Ruta de configuración incompatible con MangoHud")
    # Do not write through symlinks at or beneath the managed EnvGame paths.
    return path

def render(preset,values,*,legacy=False):
    _preset(preset)
    v=validate(values)
    folder=_safe_path(log_dir(preset))
    lines=[MARKER+json.dumps(v,sort_keys=True,separators=(",",":")),
           "# Perfil independiente; no modifica MangoHud.conf global.",
           "position="+v["position"],f"font_size={v['font']}",
           f"background_alpha={v['opacity']/100:.2f}",
           "background_color="+("101419" if legacy else "202124"),
           "text_color="+("F2F5F9" if legacy else "F0F1F4"),
           "round_corners="+("8" if legacy else "10"),
           "gpu_color="+("9BC8DA" if legacy else "BDD1EF"),
           "cpu_color="+("B7C5D8" if legacy else "D0D4DF"),
           "frametime_color="+("9BC8DA" if legacy else "A6BFE5"),
           "fps=1","frametime=1","gpu_stats=1","cpu_stats=1",
           "frame_timing="+("0" if preset=="compact" else "1"),
           "gpu_temp="+("0" if preset=="compact" else "1"),
           "cpu_temp="+("0" if preset=="compact" else "1"),
           "vram="+("0" if preset=="compact" else "1"),
           "ram="+("0" if preset=="compact" else "1"),
           "gpu_core_clock="+("1" if preset=="detail" else "0"),
           "cpu_mhz="+("1" if preset=="detail" else "0"),
           "fps_sampling_period=500"]
    if preset!="compact":
        lines.append("fps_metrics=avg,0.01")
    lines += ["toggle_hud=Shift_R+F12","toggle_logging=Shift_L+F2",
              "reload_cfg=Shift_L+F4","log_interval=0",
              f"log_duration={v['duration']}",f"output_folder={folder}",
              "permit_upload=0"]
    return "\n".join(lines)+"\n"

def _read_exact(path):
    if path.is_symlink():
        raise ValueError("No se admiten enlaces simbólicos en perfiles de EnvGame")
    try:
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd,"rb") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise ValueError("El perfil no es un archivo regular")
        raw=file.read(32769)
    if len(raw)>32768:
        raise ValueError("Perfil demasiado grande")
    return raw

def read_profile(preset):
    path=config_path(preset)
    raw=_read_exact(path)
    if raw is None:
        return dict(DEFAULTS),None
    text=raw.decode("utf-8")
    head=text.splitlines()[0] if text else ""
    if not head.startswith(MARKER):
        raise ValueError("El archivo no fue creado por EnvGame; no se sobrescribirá")
    values=validate(json.loads(head[len(MARKER):]))
    if text not in (render(preset,values),render(preset,values,legacy=True)):
        raise ValueError("El perfil fue editado externamente; no se sobrescribirá")
    return values,raw

def _managed_dir(path,base):
    path=_safe_path(path)
    # Reject links inside our envshell folder, allow XDG base paths configured by user.
    chain=[path]
    while chain[-1]!=base:
        parent=chain[-1].parent
        if parent==chain[-1]:
            raise ValueError("Directorio inválido")
        chain.append(parent)
    for entry in reversed(chain):
        if entry.is_symlink():
            raise ValueError("Directorio de EnvGame enlazado: "+str(entry))
        entry.mkdir(parents=True,exist_ok=True,mode=0o700)

def save_profile(preset,values,expected):
    path=_safe_path(config_path(preset))
    new=render(preset,values).encode()
    if _read_exact(path)!=expected:
        raise ValueError("El perfil cambió. Volvé a seleccionarlo antes de guardar")
    _managed_dir(path.parent,config_root().parent)
    _managed_dir(log_dir(preset),logs_root().parent)
    fd,tmp=tempfile.mkstemp(prefix=".envgame-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as file:
            file.write(new)
            file.flush()
            os.fsync(file.fileno())
        if _read_exact(path)!=expected:
            raise ValueError("El perfil cambió durante el guardado")
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
    return new

def launch_options(preset,vulkan_only=False):
    path=_safe_path(config_path(preset))
    return "MANGOHUD_CONFIGFILE="+shlex.quote(str(path))+(" MANGOHUD=1" if vulkan_only else " mangohud")+" %command%"

@dataclass(frozen=True)
class Log:
    path: Path
    preset: str
    mtime: float

def recent_logs(limit=40):
    def logs():
        for preset in PRESETS:
            folder=log_dir(preset)
            if folder.is_symlink() or folder.parent.is_symlink() or folder.parent.parent.is_symlink():
                continue
            try:
                for path in folder.iterdir():
                    if path.suffix.casefold()!=".csv" or path.name.casefold().endswith("_summary.csv"):
                        continue
                    try:
                        info=path.lstat()
                        if stat.S_ISREG(info.st_mode) and 0<info.st_size<=MAX_FILE:
                            yield Log(path,preset,info.st_mtime)
                    except OSError: continue
            except OSError: continue
    return heapq.nlargest(max(1,min(100,limit)),logs(),key=lambda log:log.mtime)

def _number(row,idx):
    if idx is None or idx>=len(row): return None
    try: value=float(row[idx])
    except (TypeError,ValueError): return None
    return value if math.isfinite(value) else None

def _peaks(frames,limit=240):
    step=max(1,math.ceil(len(frames)/limit))
    return tuple(max(frames[i:i+step]) for i in range(0,len(frames),step))

@dataclass(frozen=True)
class Summary:
    frames: int
    seconds: float
    average: float
    low1: float|None
    p99: float
    max_ms: float
    cpu_mean: float|None
    gpu_mean: float|None
    cpu_max_temp: float|None
    gpu_max_temp: float|None
    ram_peak: float|None
    vram_peak: float|None
    peaks: tuple
    complete: bool

def analyze(log):
    if log.path.parent!=log_dir(log.preset) or log.path.suffix.casefold()!=".csv":
        raise ValueError("Archivo fuera del historial EnvGame")
    if any(p.is_symlink() for p in (log.path.parent,log.path.parent.parent,log.path.parent.parent.parent)):
        raise ValueError("Directorio enlazado no permitido")
    fd=os.open(log.path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    frames=[]
    sums={"cpu_load":[0.,0],"gpu_load":[0.,0]}
    maxima={k:None for k in ("cpu_temp","gpu_temp","ram_used","gpu_vram_used")}
    # Detect writes during the scan; don't present a partially written file as finished.
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or not 0<info.st_size<=MAX_FILE:
            raise ValueError("CSV vacío o demasiado grande")
        with os.fdopen(fd,"r",encoding="utf-8-sig",errors="replace",newline="") as file:
            fd=-1
            reader=csv.reader(file)
            cols=None
            for i,row in enumerate(reader):
                keys=[field.strip().lower() for field in row]
                if "frametime" in keys and "fps" in keys:
                    cols={key:i for i,key in enumerate(keys)}
                    break
                if i>=31:break
            if cols is None:
                raise ValueError("No se encontró un encabezado de frames de MangoHud")
            rows=0
            first_elapsed=None
            last_elapsed=None
            for row in reader:
                rows+=1
                if rows>MAX_FRAMES:
                    raise ValueError("Captura demasiado extensa; usá 30–180 segundos")
                ft=_number(row,cols["frametime"])
                if ft is None or not 0<ft<=60000:continue
                frames.append(ft)
                elapsed=_number(row,cols.get("elapsed"))
                if elapsed is not None and elapsed>=0:
                    if first_elapsed is None:first_elapsed=elapsed
                    last_elapsed=elapsed
                for key,acc in sums.items():
                    n=_number(row,cols.get(key))
                    if n is not None and 0<=n<=100:
                        # Frame-time-weighted average approximates time-weighted sensor load.
                        acc[0]+=n*ft
                        acc[1]+=ft
                for key,old in maxima.items():
                    n=_number(row,cols.get(key))
                    if n is not None and n>=0 and (key not in ("cpu_temp","gpu_temp") or n>0):
                        maxima[key]=n if old is None else max(old,n)
                if rows%4096==0 and os.fstat(file.fileno()).st_size>MAX_FILE:
                    raise ValueError("Captura demasiado grande")
            after=os.fstat(file.fileno())
            if after.st_size!=info.st_size or after.st_mtime_ns!=info.st_mtime_ns:
                raise ValueError("La captura está cambiando; detené el registro y actualizá")
    finally:
        if fd>=0: os.close(fd)
    if not frames:
        raise ValueError("La captura todavía no tiene frames válidos")
    total=math.fsum(frames)
    # MangoHud's elapsed column is nanoseconds. Verify full-frame coverage
    # heuristically: periodic sampling cannot be reconstructed as real frames.
    span=(last_elapsed-first_elapsed)/1e6 if first_elapsed is not None and last_elapsed is not None else None
    complete=bool(span and len(frames)>=100 and abs((total-frames[0])-span)<=max(100,span*.12))
    ordered=sorted(frames)
    count=len(ordered)
    tail=ordered[-max(1,math.ceil(count*.01)):]
    avg=lambda pair: pair[0]/pair[1] if pair[1] else None
    return Summary(count,total/1000,1000*count/total,
                   1000*len(tail)/math.fsum(tail) if count>=100 else None,
                   ordered[max(0,math.ceil(count*.99)-1)],ordered[-1],
                   avg(sums["cpu_load"]),avg(sums["gpu_load"]),
                   maxima["cpu_temp"],maxima["gpu_temp"],maxima["ram_used"],maxima["gpu_vram_used"],
                   _peaks(frames),complete)
