"""Validated import/export of visual tokens, not CSS, scripts, paths or system settings."""
import json
from pathlib import Path
from gi.repository import Gtk
from utils import appearance_store as store
from utils.personalization_store import atomic

def choose(editor, save):
    dialog = Gtk.FileChooserDialog(title="Exportar perfil visual" if save else "Importar perfil visual",
        transient_for=editor.window, action=Gtk.FileChooserAction.SAVE if save else Gtk.FileChooserAction.OPEN)
    dialog.add_buttons("Cancelar", Gtk.ResponseType.CANCEL, "Exportar" if save else "Importar", Gtk.ResponseType.ACCEPT)
    flt=Gtk.FileFilter(); flt.set_name("Perfil JSON"); flt.add_pattern("*.json"); dialog.add_filter(flt)
    if save:
        dialog.set_current_name("envshell-appearance.json")
        dialog.set_do_overwrite_confirmation(True)
    try:
        if dialog.run()!=Gtk.ResponseType.ACCEPT: return
        p=Path(dialog.get_filename())
        if p.is_symlink() or p.resolve()==store.path().resolve():
            raise ValueError("Elegí un archivo de perfil separado.")
        if save:
            atomic(p,(json.dumps({"version":1,"values":store.validate(editor.values)},indent=2)+"\n").encode())
            editor.window.status.set_text("Perfil visual exportado, incluida la vista previa actual.")
        else:
            if not p.is_file() or p.stat().st_size>8192: raise ValueError("Perfil inválido.")
            data=json.loads(p.read_text())
            if not isinstance(data,dict) or set(data)!={"version","values"} or type(data["version"]) is not int or data["version"]!=1:
                raise ValueError("Versión de perfil incompatible.")
            editor.values=store.validate(data["values"])
            editor.sync(); editor.changed()
            if not editor.preview_error:
                editor.window.status.set_text("Perfil importado en vista previa. Guardá para aplicar.")
    except (OSError,ValueError) as exc:
        editor.window.status.set_text("Error de perfil: "+str(exc))
    finally: dialog.destroy()
