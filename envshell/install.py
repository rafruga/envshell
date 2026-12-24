#!/usr/bin/env python3
# Modified for EnvShell Rafruwu edition (2026-12-24).
# SPDX-License-Identifier: AGPL-3.0-only
"""EnvShell 1.0 source installer. No historical patch replay or privileged changes."""
import argparse, json, os, re, shlex, shutil, subprocess, sys, tomllib
from pathlib import Path

REQUIRED_COMMANDS=("hyprctl","systemctl","busctl","hyprlock","playerctl","pactl","wl-paste",
                   "wl-copy","cliphist","grim","slurp","awww","notify-send")
OPTIONAL_COMMANDS=("hyprshutdown","hyprpm","mangohud","wf-recorder","ffprobe","wlr-randr",
                   "hyprsunset","ddcutil","brightnessctl","nmcli","bluetoothctl","hypridle")
MODULES=("gi","cairo","fabric","loguru","setproctitle","styledwidgets","hyprpy","toml","psutil","OpenGL")
UNITS={"Panel":"envshell-panel.service","Dock":"envshell-dock.service"}

def fail(message):
    raise RuntimeError(message)

def run(args, *, cwd=None, data=None, timeout=30, codes=(0,), env=None):
    result=subprocess.run([str(a) for a in args],cwd=cwd,input=data,capture_output=True,
                          timeout=timeout,env=env,check=False)
    if result.returncode not in codes:
        fail(f"{args[0]}: "+result.stderr.decode("utf-8","replace").strip()[:500])
    return result

def project(path):
    root=path.expanduser().resolve()
    if not (root/"panel.py").is_file() and (root/"envshell/panel.py").is_file():
        root=root/"envshell"
    if not (root/"panel.py").is_file() or not (root/"dock.py").is_file():
        fail("Ejecutá desde el repositorio EnvShell o indicá --root.")
    return root

def selected_python(root,override=None):
    if override is not None:
        return override.expanduser().absolute()
    for p in (root.parent/".venv/bin/python",root/".venv/bin/python"):
        if p.is_file():return p
    return (root.parent if root.name=="envshell" else root)/".venv/bin/python"

def source_files(root):
    for directory,dirs,files in os.walk(root,followlinks=False):
        dirs[:]=[d for d in dirs if not d.startswith(".") and d not in ("__pycache__","venv","assets")
                 and not (Path(directory)/d).is_symlink()]
        for name in files:
            if name.endswith(".py"):
                p=Path(directory)/name
                if p.is_symlink():fail(f"Fuente enlazada no revisada: {p.name}")
                yield p

def dependencies(root,python):
    missing=[name for name in REQUIRED_COMMANDS if shutil.which(name) is None]
    optional=[name for name in OPTIONAL_COMMANDS if shutil.which(name) is None]
    print("Herramientas esenciales ausentes:",", ".join(missing) or "ninguna")
    print("Opcionales ausentes:",", ".join(optional) or "ninguna")
    if not python.is_file():
        print("Entorno Python no encontrado. Revisá --prepare-venv --requirements.")
        return False
    probe="""import importlib.util, json
names = %r
missing = [name for name in names if importlib.util.find_spec(name) is None]
gi_errors = []
if "gi" not in missing:
    import gi
    for name, version in (("Gtk","3.0"),("GtkLayerShell","0.1"),("Cvc","1.0")):
        try: gi.require_version(name,version)
        except ValueError: gi_errors.append(name)
print(json.dumps([missing,gi_errors]))
""" % (MODULES,)
    result=run([python,"-I","-c",probe],cwd=root,codes=(0,1),timeout=15)
    if result.returncode:
        print("No pudo inspeccionarse el entorno Python.")
        return False
    modules,typelibs=json.loads(result.stdout)
    print("Módulos Python ausentes:",", ".join(modules) or "ninguno")
    print("Typelibs GTK/Cvc ausentes:",", ".join(typelibs) or "ninguno")
    print("Hymission requiere su propia comprobación de compatibilidad con Hyprland.")
    if missing:
        print("Instalá los paquetes correspondientes con pacman antes de activar (sin actualizaciones parciales).")
    return not (missing or modules or typelibs)

def prepare_venv(python,requirements):
    if requirements is None or not requirements.is_file():
        fail("Indicá --requirements con el archivo revisado del proyecto.")
    venv=python.parent.parent
    if venv.exists() or venv.is_symlink():fail("Ya existe un entorno virtual; no se reemplazará.")
    if not shutil.which("uv"):fail("Se necesita uv para crear Python 3.12.")
    if python.name!="python" or python.parent.name!="bin":fail("Ruta de venv inesperada.")
    print("Creando entorno de Python 3.12 con las dependencias indicadas por el usuario.")
    subprocess.run(["uv","venv","--python","3.12",str(venv)],check=True)
    subprocess.run(["uv","pip","install","--python",str(python),"-r",str(requirements.resolve())],check=True)
    print("Entorno creado. Comprobá --dependencies. Si falla una instalación, no se borra el entorno.")

def unit_text(root,python,role):
    if not re.fullmatch(r"[/A-Za-z0-9_. -]+",str(root)) or not re.fullmatch(r"[/A-Za-z0-9_. -]+",str(python)):
        fail("Ruta no compatible con la plantilla systemd.")
    return (f"""[Unit]
Description=EnvShell {role}
PartOf=graphical-session.target
After=graphical-session.target
ConditionEnvironment=WAYLAND_DISPLAY
ConditionEnvironment=HYPRLAND_INSTANCE_SIGNATURE

[Service]
Type=simple
WorkingDirectory={root}
ExecStart="{python}" "{root/(role.lower()+'.py')}"
Restart=on-failure
RestartSec=2
KillSignal=SIGINT
KillMode=process
TimeoutStopSec=8s

[Install]
WantedBy=graphical-session.target
""").encode()

def config_dir():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home()/".config")

def user_units(root,python,create):
    if not python.is_file():fail("Necesitás preparar el entorno Python primero.")
    directory=config_dir()/"systemd/user"
    planned=[]
    for role,name in UNITS.items():
        p=directory/name
        expected=unit_text(root,python,role)
        if p.is_symlink():fail(f"Unidad enlazada; se conserva: {name}")
        if p.exists():
            if p.read_bytes()!=expected:
                fail(f"Unidad existente distinta: {name}. Revisala manualmente; no se sobrescribe.")
        elif create:planned.append((p,expected))
        else:fail(f"Falta {name}. Ejecutá --setup-user.")
    done=[]
    try:
        for p,data in planned:
            p.parent.mkdir(parents=True,exist_ok=True)
            # O_EXCL prevents clobbering existing user services.
            fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o644)
            done.append(p)
            with os.fdopen(fd,"wb") as f:f.write(data);f.flush();os.fsync(f.fileno())
    except Exception:
        for p in done:p.unlink()
        raise
    print(f"Servicios creados: {len(planned)}; los existentes se preservaron.")

def activate(root,python):
    user_units(root,python,False)
    if not dependencies(root,python):fail("Dependencias incompletas.")
    def ctl(*args,codes=(0,)):
        return run(["systemctl","--user",*args],codes=codes,timeout=30)
    if ctl("is-active","--quiet","graphical-session.target",codes=(0,3,4)).returncode:
        fail("La sesión gráfica no está activa. Ingresá a Hyprland con UWSM.")
    env=dict(line.split("=",1) for line in ctl("show-environment").stdout.decode().splitlines() if "=" in line)
    for name in ("WAYLAND_DISPLAY","HYPRLAND_INSTANCE_SIGNATURE"):
        if not os.environ.get(name) or env.get(name)!=os.environ[name]:fail(f"Entorno UWSM no coincide: {name}")
    current=ctl("show",UNITS["Panel"],"-p","MainPID","--value",codes=(0,1)).stdout.decode().strip()
    pid=int(current) if current.isdecimal() else 0
    for bus in ("org.freedesktop.Notifications","org.kde.StatusNotifierWatcher","org.envshell.Panel","org.envshell.Launcher","org.envshell.Game"):
        present=run(["busctl","--user","call","org.freedesktop.DBus","/org/freedesktop/DBus",
                     "org.freedesktop.DBus","NameHasOwner","s",bus],timeout=5).stdout.strip()
        if present==b"b false":continue
        if present!=b"b true":fail(f"No se pudo verificar propietario de {bus}.")
        result=run(["busctl","--user","call","org.freedesktop.DBus","/org/freedesktop/DBus",
                    "org.freedesktop.DBus","GetNameOwner","s",bus],timeout=5)
        owner=run(["busctl","--user","call","org.freedesktop.DBus","/org/freedesktop/DBus",
                   "org.freedesktop.DBus","GetConnectionUnixProcessID","s",shlex.split(result.stdout.decode())[1]],
                  timeout=5).stdout.decode().split()
        if len(owner)!=2 or owner[0]!="u" or not pid or owner[1]!=str(pid):
            fail(f"{bus} pertenece a otro proceso. No se detendrá ni reemplazará.")
    ctl("daemon-reload")
    ctl("enable","--now",*UNITS.values())
    print("Panel y Dock habilitados; comprobá sus estados con systemctl --user status.")
    print("No se activó el greeter, no se cambió Hyprland ni se detuvo otro shell.")

def check_source(root):
    paths=list(source_files(root))+[root/"assets/generate_assets.py"]
    for p in paths:
        compile(p.read_bytes(),str(p),"exec",dont_inherit=True)
    for name in ("default_config.toml","example_config.toml"):
        with (root/"config"/name).open("rb") as f:
            tomllib.load(f)
    if not (root/"modules/envlight/envspace.py").is_file():
        fail("Falta EnvSpace")
    print(f"Fuente válida: {len(paths)} archivos Python, TOML válido. No se modificó nada.")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    for option in ("check","dependencies","prepare-venv","setup-user","activate"):
        group.add_argument("--"+option,action="store_true")
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument("--python",type=Path)
    parser.add_argument("--requirements",type=Path)
    args=parser.parse_args()
    if os.geteuid()==0:fail("Ejecutá como usuario normal, sin sudo.")
    root=project(args.root);python=selected_python(root,args.python)
    if args.check:check_source(root)
    elif args.dependencies:
        if not dependencies(root,python):sys.exit(1)
    elif args.prepare_venv:prepare_venv(python,args.requirements or root.parent/"requirements.cachyos.txt")
    elif args.setup_user:
        user_units(root,python,True)
        print("No se inició ningún servicio. Usá --activate solo después de integrar Hyprland.")
    elif args.activate:activate(root,python)


if __name__=="__main__":
    try:main()
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
        print("Error:",exc,file=sys.stderr);sys.exit(1)
