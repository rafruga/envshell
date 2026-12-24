"""Optional dock shortcuts; never enumerate or delete files."""
from pathlib import Path
from gi.repository import Gtk, GLib
from loguru import logger
from utils.personalization_store import read
from utils.app_scope import spawn_scoped

def configured():
    try:
        values=read()
        return [kind for kind in ("downloads","trash") if values[kind]]
    except (OSError,ValueError) as exc:
        logger.warning("[Dock] Utilidades: {}",exc)
        return []

def destination(kind):
    if kind=="trash": return "trash:///"
    p=GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
    return str(Path(p)) if p else str(Path.home()/"Downloads")

def open_utility(kind):
    try:
        target=destination(kind)
        if kind=="downloads" and not Path(target).is_dir():
            raise OSError("La carpeta Descargas no existe.")
        spawn_scoped(["gio","open",target])
    except (OSError,ValueError,RuntimeError) as exc:
        logger.warning("[Dock] No se pudo abrir {}: {}",kind,exc)

def artwork(kind,size):
    names=("folder-download","folder-download-symbolic","folder") if kind=="downloads" else ("user-trash","user-trash-symbolic","folder")
    theme=Gtk.IconTheme.get_default()
    for name in names:
        try:
            return theme.load_icon(name,size,Gtk.IconLookupFlags.FORCE_SIZE)
        except GLib.Error: pass
    return None
