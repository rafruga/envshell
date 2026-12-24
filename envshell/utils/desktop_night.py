"""Native hyprsunset profiles, isolated from personal Hyprland config."""
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from utils.envdisplay import config_dir

DEFAULT={"mode":"off","temperature":4000,"start":"20:00","end":"07:00","resume":"on"}
PREFIX="# EnvShell Night v1 "
def path(): return Path(os.environ.get("XDG_CONFIG_HOME",Path.home()/".config"))/"hypr/hyprsunset.conf"
def validate(v):
    if not isinstance(v,dict): raise ValueError("Perfil inválido.")
    r=DEFAULT|v
    if r["mode"] not in ("off","on","auto") or type(r["temperature"])!=int or not 2500<=r["temperature"]<=6000:
        raise ValueError("Modo o temperatura inválidos.")
    for k in ("start","end"):
        if not isinstance(r[k],str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",r[k]): raise ValueError("Usá HH:MM (24 horas).")
    if r["resume"] not in ("on","auto"): raise ValueError("Modo de reanudación inválido.")
    if r["mode"] in ("on","auto"): r["resume"]=r["mode"]
    if r["start"]==r["end"]: raise ValueError("Los horarios deben ser diferentes.")
    return {k:r[k] for k in DEFAULT}
def read():
    p=path()
    if not p.exists(): return DEFAULT.copy()
    text=p.read_text()
    first=text.splitlines()[0] if text else ""
    if not first.startswith(PREFIX): raise RuntimeError("Existe hyprsunset.conf personal; no se modificará.")
    return validate(json.loads(first[len(PREFIX):]))
def is_warm(p, now=None):
    if p["mode"]=="on": return True
    if p["mode"]=="off": return False
    t=(now or datetime.now()).strftime("%H:%M")
    return p["start"]<=t<p["end"] if p["start"]<p["end"] else t>=p["start"] or t<p["end"]
def render(p):
    p=validate(p); text=PREFIX+json.dumps(p,sort_keys=True)+"\n"
    def profile(at,warm):
        setting=f"temperature = {p['temperature']}" if warm else "identity = true"
        return f"\nprofile {{\n    time = {at}\n    {setting}\n}}\n"
    if p["mode"]=="auto":
        for at,warm in sorted([[p["start"],True],[p["end"],False]]): text+=profile(at,warm)
    else: text+=profile("00:00",p["mode"]=="on")
    return text
def service(*args):
    p=subprocess.run(["systemctl","--user",*args,"hyprsunset.service"],text=True,capture_output=True,timeout=15)
    if p.returncode: raise RuntimeError((p.stderr.strip() or "hyprsunset.service no disponible")[:250])
def write_text(p,text):
    p.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix="."+p.name,dir=p.parent)
    try:
        with os.fdopen(fd,"w") as f: f.write(text)
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
def apply(p):
    p=validate(p); conf=path()
    lockpath=config_dir()/"night.lock"; lockpath.parent.mkdir(parents=True,exist_ok=True)
    with open(lockpath,"a") as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        prev=read()
        original=conf.read_text() if conf.exists() else None
        # Refuse to take over an externally managed active service.
        if original is None:
            active=subprocess.run(["systemctl","--user","is-active","--quiet","hyprsunset.service"],timeout=4)
            if active.returncode==0: raise RuntimeError("hyprsunset ya funciona fuera de EnvShell.")
            if p["mode"]=="off":
                write_text(conf,render(p)); return
        write_text(conf,render(p))
        try:
            if p["mode"]=="off": service("disable","--now")
            else:
                service("enable")
                service("restart")
                service("is-active","--quiet")
        except Exception:
            if original is None: conf.unlink(missing_ok=True)
            else: write_text(conf,original)
            try:
                if prev["mode"]=="off": service("disable","--now")
                else: service("enable"); service("restart")
            except Exception: pass
            raise
def toggle():
    p=read(); p["mode"]="off" if p["mode"]!="off" else p["resume"]; apply(p)
