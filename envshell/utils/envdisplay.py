"""Output management via wlr-randr. Preview confirmation is owned by a child process."""
import fcntl
import json
import math
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import tempfile
import time

TRANSFORMS = ("normal","90","180","270","flipped","flipped-90","flipped-180","flipped-270")
NAME = re.compile(r"[A-Za-z0-9_.-]{1,80}\Z")
MODE = re.compile(r"(\d+)x(\d+)@(\d+(?:\.\d+)?)Hz\Z")
MODE_LINE = re.compile(r"\s+(\d+)x(\d+)\s+px,\s+(\d+(?:\.\d+)?)\s+Hz(?:\s+\(([^)]*)\))?")
SECONDS = 20

def config_dir():
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home()/".config"))/"envshell"

def atomic_json(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="."+path.name)
    try:
        with os.fdopen(fd,"w") as f:
            json.dump(value,f,indent=2)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def command(args, timeout=6):
    p = subprocess.run(args,capture_output=True,text=True,timeout=timeout,env={**os.environ,"LC_ALL":"C"})
    if p.returncode: raise RuntimeError((p.stderr.strip() or p.stdout.strip() or "Comando falló")[:300])
    return p.stdout

def parse_outputs(text):
    devices=[]; current=None
    for line in text.splitlines():
        if line and not line[0].isspace():
            name, _, description = line.partition(" ")
            current={"name":name,"description":description.strip().strip('"'),"modes":[]}
            if NAME.fullmatch(name): devices.append(current)
            else: current=None
        if current is None: continue
        info=line.strip()
        if info.startswith("Enabled:"): current["enabled"]=info.split(": ",1)[-1]=="yes"
        elif info.startswith("Position:"):
            current["position"]=[int(q.strip()) for q in info.split(": ",1)[1].split(",")]
        elif info.startswith("Transform:"): current["transform"]=info.split(": ",1)[1]
        elif info.startswith("Scale:"): current["scale"]=float(info.split(": ",1)[1])
        elif info.startswith("Serial:"): current["serial"]=info.split(": ",1)[1]
        else:
            m=MODE_LINE.fullmatch(line)
            if m:
                mode=f"{m[1]}x{m[2]}@{m[3]}Hz"
                if mode not in current["modes"]: current["modes"].append(mode)
                if "current" in (m[4] or "").split(", ") or "current" in (m[4] or ""):
                    current["mode"]=mode
    return [d for d in devices if d.get("enabled") and d.get("mode") and len(d.get("position",[]))==2
            and d.get("transform") in TRANSFORMS and math.isfinite(d.get("scale",0)) and d.get("scale",0)>0]

def outputs(): return parse_outputs(command(["wlr-randr"]))
def identity(d): return (d["name"],d["description"],d.get("serial",""))
def snapshot(d): return {k:d[k] for k in ("name","description","mode","scale","position","transform")} | {"serial":d.get("serial","")}

def validated(request,d):
    if tuple(request.get(k,"") for k in ("name","description","serial"))!=identity(d):
        raise ValueError("El monitor cambió. Actualizá la lista.")
    mode=request["mode"]; scale=float(request["scale"]); pos=request["position"]; transform=request["transform"]
    if mode not in d["modes"] or not MODE.fullmatch(mode): raise ValueError("Modo no anunciado por el monitor.")
    if not math.isfinite(scale) or not 0.5<=scale<=4: raise ValueError("Escala fuera de rango.")
    if not isinstance(pos,list) or len(pos)!=2 or any(type(x)!=int or abs(x)>16000 for x in pos): raise ValueError("Posición inválida.")
    if transform not in TRANSFORMS: raise ValueError("Orientación inválida.")
    return snapshot(d) | {"mode":mode,"scale":scale,"position":pos,"transform":transform}

def args_for(d, dry=False):
    return ["wlr-randr",*(["--dryrun"] if dry else []),"--output",d["name"],"--mode",d["mode"],
            "--scale",str(d["scale"]),"--pos",f"{d['position'][0]},{d['position'][1]}","--transform",d["transform"]]
def equivalent(a,b):
    ma,mb=MODE.fullmatch(a["mode"]),MODE.fullmatch(b["mode"])
    return (identity(a)==identity(b) and ma and mb and ma.groups()[:2]==mb.groups()[:2]
            and abs(float(ma[3])-float(mb[3]))<0.01 and abs(a["scale"]-b["scale"])<0.01
            and a["position"]==b["position"] and a["transform"]==b["transform"])

def apply(d, dry=True):
    if dry: command(args_for(d,True))
    command(args_for(d))
    for _ in range(8):
        time.sleep(.2)
        found=next((n for n in outputs() if identity(n)==identity(d)),None)
        if found and equivalent(found,d): return
    raise RuntimeError("El monitor no confirmó los parámetros.")

def lock():
    path=config_dir()/"display.lock"; path.parent.mkdir(parents=True,exist_ok=True)
    f=open(path,"a");
    try: fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError: f.close(); raise RuntimeError("Otra prueba de pantalla está en curso.")
    return f

def profile():
    p=config_dir()/"display.json"
    if not p.exists(): return {}
    result=json.loads(p.read_text())
    if not isinstance(result,dict): raise ValueError("Perfil de pantalla inválido")
    return result

def emit(status, message):
    print(json.dumps({"status":status,"message":message}),flush=True)

def test(request, stream):
    with lock():
        current=next((o for o in outputs() if o["name"]==request.get("name")),None)
        if not current: raise RuntimeError("Monitor no disponible")
        previous=snapshot(current); desired=validated(request,current)
        if equivalent(previous,desired):
            emit("done","La configuración ya está aplicada."); return
        saved=profile()
        # Preview; even a failure after wlr-randr starts triggers restoration.
        command(args_for(desired,True))
        committed=False
        try:
            apply(desired,dry=False)
            emit("testing",f"Confirmá en {SECONDS} segundos.")
            ready,_,_=select.select([stream],[],[],SECONDS)
            if ready and stream.readline().strip()=="keep":
                saved[desired["name"]]=desired
                atomic_json(config_dir()/"display.json",saved)
                committed=True
                emit("done","Configuración confirmada y guardada.")
        finally:
            if not committed:
                apply(previous)
                emit("reverted","Configuración anterior restaurada.")

def restore():
    saved=profile()
    if not saved: return
    with lock():
        for current in outputs():
            wanted=saved.get(current["name"])
            if not isinstance(wanted,dict): continue
            try: desired=validated(wanted,current)
            except (ValueError,KeyError,TypeError): continue
            if equivalent(current,desired): continue
            try: apply(desired)
            except Exception:
                apply(snapshot(current))
                raise

def main():
    try:
        if sys.argv[1:]==["--restore"]:
            time.sleep(.6); restore()
        elif sys.argv[1:]==["--test"]:
            request=json.loads(sys.stdin.readline())
            test(request,sys.stdin)
        else: raise ValueError("Acción desconocida.")
    except (OSError,ValueError,RuntimeError,KeyError,subprocess.SubprocessError) as exc:
        emit("error",str(exc)); return 1
    return 0

if __name__=="__main__": raise SystemExit(main())
