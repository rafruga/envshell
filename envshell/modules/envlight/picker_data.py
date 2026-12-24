"""Data sources for EnvLight's window, emoji and wallpaper modes."""
from dataclasses import dataclass
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unicodedata
from utils.app_scope import spawn_scoped

def normalized(text):
    return "".join(ch for ch in unicodedata.normalize("NFKD", str(text or "").casefold())
                   if not unicodedata.combining(ch))

def matches(query, *fields):
    surface = " ".join(normalized(field) for field in fields)
    return all(word in surface for word in normalized(query).split())

ADDRESS = re.compile(r"0x[0-9a-fA-F]+\Z")

@dataclass(frozen=True)
class Client:
    address: str
    title: str
    app_class: str
    workspace: str
    history: int
    active: bool
    stable_id: str = ""
    preview_extent: int = 1200
    preview_width: int = 1200
    preview_height: int = 800

def parse_clients(data):
    if not isinstance(data, list):
        raise ValueError("Respuesta de ventanas inválida")
    result = []
    for item in data:
        if not isinstance(item, dict) or not item.get("mapped", True) or item.get("hidden", False):
            continue
        addr = item.get("address")
        if not isinstance(addr, str) or not ADDRESS.fullmatch(addr):
            continue
        workspace = item.get("workspace")
        if not isinstance(workspace, dict):
            continue
        # Keep normal workspaces; hidden scratchpads require separate special
        # workspace handling and aren't exposed as ordinary windows.
        wid = workspace.get("id", 0)
        if not isinstance(wid, int) or wid <= 0:
            continue
        history = item.get("focusHistoryID", 100000)
        if not isinstance(history, int) or history < 0:
            history = 100000
        app = str(item.get("class") or item.get("initialClass") or "Aplicación")[:120]
        title = str(item.get("title") or app)[:250]
        name = str(workspace.get("name") or wid)[:60]
        stable = item.get("stableId")
        stable = str(stable) if isinstance(stable, (str, int)) and not isinstance(stable, bool) else ""
        size = item.get("size")
        width,height = size if isinstance(size, list) and len(size)==2 and all(type(n) is int and 0<n<=16000 for n in size) else (1200,800)
        result.append(Client(addr,title,app,name,history,history==0,stable,max(width,height),width,height))
    # Focused window goes after the previously focused windows.
    return sorted(result, key=lambda c:(c.active,c.history,c.title.casefold()))

def get_windows():
    try:
        output = subprocess.check_output(["hyprctl","-j","clients"], timeout=2, stderr=subprocess.DEVNULL)
        return parse_clients(json.loads(output))
    except (OSError, subprocess.SubprocessError, ValueError):
        raise RuntimeError("No se pudieron consultar las ventanas") from None

def focus_window(address):
    if not isinstance(address,str) or not ADDRESS.fullmatch(address):
        raise ValueError("Ventana inválida")
    try:
        # Prefer the current Lua syntax; the legacy command is the one
        # already used by the working EnvShell dock.
        commands = [
            ["hyprctl","eval",'hl.dispatch(hl.dsp.focus({ window = "address:'+address+'" }))'],
            ["hyprctl","dispatch","focuswindow","address:"+address],
        ]
        for args in commands:
            result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    timeout=3, check=False, text=True)
            if result.returncode == 0 and result.stdout.strip().lower() == "ok":
                return
        raise RuntimeError("La ventana ya no está disponible")
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("No se pudo enfocar la ventana") from None

@dataclass(frozen=True)
class Emoji:
    char: str
    name: str
    group: str
    subgroup: str

GROUP_ES = {
    "Smileys & Emotion":"Caras y emociones",
    "People & Body":"Personas y cuerpo",
    "Animals & Nature":"Animales y naturaleza",
    "Food & Drink":"Comida y bebida",
    "Travel & Places":"Viajes y lugares",
    "Activities":"Actividades",
    "Objects":"Objetos",
    "Symbols":"Símbolos",
    "Flags":"Banderas",
}
# Spanish keywords for common searches; the complete Unicode names remain searchable.
ALIASES = {
    "😂":"risa reír llorar gracioso jajaja lágrimas",
    "🤣":"risa carcajada reír", "😊":"sonrisa feliz tímido",
    "😀":"sonrisa feliz alegría", "😄":"sonrisa feliz alegría reír",
    "🥹":"llorar tierno emoción lágrimas", "😭":"llorar tristeza lágrimas",
    "❤️":"corazón amor rojo pareja", "🩷":"corazón amor rosa",
    "💙":"corazón azul amor", "💜":"corazón morado lila amor",
    "🔥":"fuego llama caliente lit", "✨":"brillo estrellas destellos",
    "⭐":"estrella favorito", "💀":"calavera muerte cráneo",
    "👻":"fantasma halloween", "🤍":"corazón blanco amor",
    "🥰":"amor cariño enamorado", "😍":"enamorado amor ojos corazón",
    "😎":"lentes gafas cool", "👀":"ojos mirar ver",
    "👍":"pulgar arriba bien ok", "👎":"pulgar abajo mal",
    "🙏":"gracias rezar manos", "🤝":"trato manos acuerdo",
    "🎉":"fiesta celebrar cumpleaños confeti", "🎂":"torta pastel cumpleaños",
    "🎮":"juego mando gaming consola", "🎧":"auricular música audio",
    "🎵":"música nota", "🎶":"música melodía",
    "🐈":"gato", "🐱":"gato cara", "🐶":"perro cachorro",
    "🐕":"perro", "🍔":"hamburguesa burger comida", "🍕":"pizza comida",
    "☕":"café caliente bebida", "💻":"pc laptop ordenador computadora",
    "🖥️":"pc monitor computadora pantalla", "✅":"correcto check listo",
    "❌":"error cruz no", "⚡":"rayo energía electricidad",
    "🇵🇾":"paraguay bandera", "🇦🇷":"argentina bandera",
    "🇧🇷":"brasil bandera", "🌙":"luna noche", "☀️":"sol día",
    "🤔":"pensar duda", "😅":"vergüenza nervios risa", "🫂":"abrazo abrazar",
    "🫶":"corazón manos amor", "🫠":"derretido calor",
}
POPULAR = tuple(ALIASES)[:32]
EMOJI_LINE = re.compile(r"^([0-9A-F ]+)\s*;\s*fully-qualified\s*#\s*(\S+)\s+E[\d.]+\s+(.+)$")

def parse_emojis(lines):
    items = []
    group = subgroup = ""
    for line in lines:
        line = line.strip()
        if line.startswith("# group: "):
            group = line[9:]
        elif line.startswith("# subgroup: "):
            subgroup = line[12:]
        else:
            m = EMOJI_LINE.match(line)
            if m:
                codes, char, name = m.groups()
                try:
                    # Use codepoints, preserving ZWJ/variation selectors.
                    char = "".join(chr(int(part,16)) for part in codes.split())
                except ValueError:
                    continue
                items.append(Emoji(char,name,group,subgroup))
    return items

def get_emojis(path=Path("/usr/share/unicode/emoji/emoji-test.txt")):
    try:
        with path.open(encoding="utf-8") as file:
            return parse_emojis(file)
    except (OSError, UnicodeError):
        raise RuntimeError("Instalá el paquete unicode-emoji") from None

def find_emojis(items, query, recent=()):
    if not query:
        table = {e.char:e for e in items}
        keys = list(dict.fromkeys([*recent,*POPULAR]))
        return [table[k] for k in keys if k in table][:40]
    found = [e for e in items if matches(query,e.char,e.name,e.group,e.subgroup,
                                          GROUP_ES.get(e.group,""),ALIASES.get(e.char,""))]
    q = normalized(query)
    return sorted(found, key=lambda e:(
        0 if q in (normalized(e.char),normalized(e.name)) else
        1 if normalized(e.name).startswith(q) else
        2 if q in normalized(ALIASES.get(e.char,"")) else 3))[:80]

FORMATS = {".png",".jpg",".jpeg",".webp",".bmp",".gif",".tiff",".tif"}
MAX_WALLPAPERS = 800

def pictures_dir():
    default = Path.home()/"Pictures"
    if shutil.which("xdg-user-dir"):
        try:
            value = subprocess.check_output(["xdg-user-dir","PICTURES"],timeout=2,
                     text=True,stderr=subprocess.DEVNULL).strip()
            if value and Path(value).is_absolute() and Path(value) != Path.home():
                return Path(value)
        except (OSError,subprocess.SubprocessError):
            pass
    return default

def valid_wallpaper(path):
    return (path.is_absolute() and path.suffix.casefold() in FORMATS and
            path.is_file() and path.stat().st_size <= 80_000_000)

def scan_wallpapers(roots=None):
    if roots is None:
        # Exclude the screenshot archive by default. Include Pictures and
        # the dedicated wallpaper library, without scanning all of HOME.
        pictures = pictures_dir()
        roots = [pictures/"Wallpapers", Path.home()/"Wallpapers", pictures]
    result = {}
    for root in roots:
        for directory, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = sorted(x for x in dirs if not x.startswith(".")
                             and x.casefold() not in ("screenshots","capturas","capturas de pantalla")
                             and not (Path(directory)/x).is_symlink())
            for name in sorted(files):
                if name.startswith("."):
                    continue
                path = Path(directory)/name
                try:
                    if valid_wallpaper(path):
                        real = path.resolve()
                        result[str(real)] = real
                except OSError:
                    continue
                if len(result) >= MAX_WALLPAPERS:
                    break
            if len(result) >= MAX_WALLPAPERS:
                break
        if len(result) >= MAX_WALLPAPERS:
            break
    return sorted(result.values(),key=lambda p:(p.name.casefold(),str(p)))

def find_wallpapers(items, query, current=None):
    if query:
        # Allow pasting an explicit absolute local image path.
        try:
            path = Path(query).expanduser()
            if valid_wallpaper(path):
                return [path.resolve()]
        except (OSError, ValueError):
            pass
    matches_list = [p for p in items if matches(query,p.name,str(p.parent))]
    return sorted(matches_list,key=lambda p:(p!=current,p.name.casefold()))[:45]

class WallpaperService:
    """Own a selected wallpaper, not Noctalia's settings or another daemon."""
    def __init__(self, state=None):
        self.state = state or (Path(os.environ.get("XDG_CONFIG_HOME",Path.home()/".config"))/
                               "envshell"/"wallpaper.json")
        self._lock = threading.RLock()
        self._proc = None

    def current(self):
        try:
            if self.state.is_symlink():
                return None
            data = json.loads(self.state.read_text(encoding="utf-8"))
            path = Path(data["wallpaper"])
            return path if valid_wallpaper(path) else None
        except (OSError,ValueError,KeyError,TypeError):
            return None

    def _query(self):
        try:
            return subprocess.run(["awww","query"],stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL,timeout=1).returncode == 0
        except (OSError,subprocess.SubprocessError):
            return False

    def _ensure(self):
        if not shutil.which("awww") or not shutil.which("awww-daemon"):
            raise RuntimeError("Instalá awww")
        if self._query():
            return
        # One backend per Wayland display. Don't kill an existing instance.
        self._proc=spawn_scoped(["awww-daemon"], background=True)
        for _ in range(30):
            if self._query():
                return
            if self._proc.poll() not in (None,0):
                break
            time.sleep(.1)
        raise RuntimeError("No se pudo iniciar awww-daemon")

    def _save(self, path):
        self.state.parent.mkdir(parents=True,exist_ok=True)
        if self.state.is_symlink():
            raise RuntimeError("La configuración del wallpaper es un enlace")
        fd, filename = tempfile.mkstemp(prefix=".wallpaper-",dir=self.state.parent)
        try:
            with os.fdopen(fd,"w",encoding="utf-8") as file:
                json.dump({"wallpaper":str(path)},file,ensure_ascii=False)
                file.write("\n")
            os.replace(filename,self.state)
        finally:
            if os.path.exists(filename):
                os.unlink(filename)

    def apply(self, path, *, persist=True, animate=True):
        with self._lock:
            try:
                path = Path(path).expanduser().resolve()
                if not valid_wallpaper(path):
                    raise RuntimeError("Imagen no disponible o demasiado grande")
                if persist and self.state.is_symlink():
                    raise RuntimeError("Configuración no válida")
                self._ensure()
                args = ["awww","img","--transition-type","fade" if animate else "none",
                        "--transition-duration","0.45","--transition-fps","60",str(path)]
                subprocess.run(args,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                               timeout=12,check=True)
                if persist:
                    self._save(path)
            except (OSError,subprocess.SubprocessError):
                raise RuntimeError("No se pudo aplicar el fondo") from None
            return path

    def restore(self):
        with self._lock:
            path = self.current()
            if path:
                # Don't launch the wallpaper backend on first install until
                # the user actually selects a wallpaper.
                return self.apply(path,persist=False,animate=False)
        return None
