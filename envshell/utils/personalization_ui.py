"""Native EnvSettings controls for scheduled wallpapers and safe shortcut editing."""
import threading
import subprocess
from pathlib import Path
from gi.repository import Gtk, Gdk, GLib
from utils import personalization_store as store
from utils import shortcut_editor as shortcuts

def message(text=""):
    label=Gtk.Label(label=text,xalign=0)
    label.set_line_wrap(True)
    label.get_style_context().add_class("muted")
    return label

def chooser(window, action, title):
    dialog=Gtk.FileChooserDialog(title=title,transient_for=window,action=action)
    dialog.add_buttons("Cancelar",Gtk.ResponseType.CANCEL,"Elegir",Gtk.ResponseType.ACCEPT)
    try:
        return dialog.get_filename() if dialog.run()==Gtk.ResponseType.ACCEPT else None
    finally: dialog.destroy()

def build_personalization(window):
    page=window.page("personalization","Personalización","Fondos programados, accesos del dock y atajos del escritorio.")
    try: initial=store.read()
    except (OSError,ValueError) as exc:
        page.pack_start(message(str(exc)),False,False,0)
        initial=None
    if initial is not None:
        build_preferences(window,page,initial)
    build_shortcuts(window,page)

def build_preferences(w,page,initial):
    g=w.group(page,"Fondos dinámicos")
    values=initial.copy()
    mode=Gtk.ComboBoxText()
    for key,title in (("off","Desactivados"),("rotate","Rotación"),("daynight","Día y noche")):
        mode.append(key,title)
    mode.set_active_id(values["mode"])
    w.row(g,"Modo","Se respeta tu fondo actual mientras está desactivado.",mode)
    controls={}
    def path_row(key,title,action):
        b=Gtk.Button(label=Path(values[key]).name if values[key] else "Elegir…")
        b.set_tooltip_text(values[key] or None)
        def pick(*_):
            val=chooser(w,action,title)
            if val:
                values[key]=val
                b.set_label(Path(val).name[:30]); b.set_tooltip_text(val)
        b.connect("clicked",pick)
        controls[key]=b
        w.row(g,title,"",b)
    path_row("folder","Carpeta de rotación",Gtk.FileChooserAction.SELECT_FOLDER)
    def spin(key,title,lo,hi,desc=""):
        widget=Gtk.SpinButton.new_with_range(lo,hi,1)
        widget.set_value(values[key])
        widget.connect("value-changed",lambda v:values.__setitem__(key,v.get_value_as_int()))
        controls[key]=widget
        w.row(g,title,desc,widget)
    spin("interval","Cambiar cada",5,1440,"Minutos · imágenes de la carpeta, sin subcarpetas.")
    path_row("day","Imagen de día",Gtk.FileChooserAction.OPEN)
    path_row("night","Imagen de noche",Gtk.FileChooserAction.OPEN)
    spin("dawn","Inicio del día",0,23,"Hora local (0–23).")
    spin("dusk","Inicio de la noche",0,23,"Hora local (0–23).")
    def mode_changed(*_):
        values["mode"]=mode.get_active_id()
        for key in ("folder","interval","day","night","dawn","dusk"):
            controls[key].set_sensitive(values["mode"]==("rotate" if key in ("folder","interval") else "daynight"))
    mode.connect("changed",mode_changed); mode_changed()
    g=w.group(page,"Utilidades del dock")
    if w.config.get("Dock",{}).get("experimental") is False:
        g.pack_start(message("Estos accesos corresponden al dock experimental con magnificación."),False,False,0)
    for key,title,desc in (("downloads","Descargas","Abre tu carpeta de descargas del sistema."),("trash","Papelera","Abre la papelera del sistema; nunca borra archivos por sí sola.")):
        toggle=Gtk.Switch(active=values[key])
        toggle.connect("notify::active",lambda b,_,key=key:values.__setitem__(key,b.get_active()))
        w.row(g,title,desc,toggle)
    status=message("Los cambios de esta sección se guardan por separado.")
    def apply(*_):
        nonlocal initial
        try:
            from modules.envlight.picker_data import valid_wallpaper
            store.validate(values)
            if values["mode"]=="rotate":
                from utils.wallpaper_schedule import candidates
                if not candidates(values["folder"]): raise ValueError("Elegí una carpeta con imágenes compatibles.")
            if values["mode"]=="daynight":
                if not all(values[k] and valid_wallpaper(Path(values[k])) for k in ("day","night")):
                    raise ValueError("Elegí dos imágenes válidas.")
            dock_changed=any(values[k]!=initial[k] for k in ("downloads","trash"))
            initial=store.write(values,initial)
            status.set_text("Guardado. Los fondos se actualizan en hasta 30 s."+
                            (" Reiniciá envshell-dock.service para ver los accesos." if dock_changed else ""))
        except (ValueError,OSError) as exc: status.set_text("No se guardó: "+str(exc))
    w.button(g,"Guardar automatizaciones","No afecta las preferencias pendientes de otras páginas.","Aplicar",apply)
    page.pack_start(status,False,False,0)

def build_shortcuts(w,page):
    g=w.group(page,"Gestor de atajos")
    note=message("Solo accesos directos de EnvShell en binds.lua. Super+Tab, EnvSpace, teclas multimedia y atajos nativos se conservan.")
    page.pack_start(note,False,False,0)
    try:
        source=shortcuts.read_text()
        rows=shortcuts.entries(source)
    except (OSError,ValueError) as exc:
        note.set_text(str(exc)); return
    if not rows:
        note.set_text("No se encontraron accesos compatibles. No se modificó nada.")
        return
    widgets=[]
    for key,title in shortcuts.NAMES.items():
        if key not in rows: continue
        box=Gtk.Box(spacing=6)
        entry=Gtk.Entry(text=rows[key][0],width_chars=20,max_length=60)
        entry.set_tooltip_text("Ejemplo: Super + Shift + F8")
        button=Gtk.Button(label="Aplicar")
        box.pack_start(entry,False,False,0)
        box.pack_start(button,False,False,0)
        w.row(g,title,"",box)
        widgets.append((key,entry,button))
    status=message("Se comprueban los atajos activos antes y después de guardar.")
    page.pack_start(status,False,False,0)
    def save(_button,key,entry):
        nonlocal source
        combo=entry.get_text()
        try:
            _,name=shortcuts.parse_combo(combo)
            result=Gdk.Keymap.get_default().get_entries_for_keyval(Gdk.keyval_from_name(name.lower() if len(name)==1 or name in ("Space","Period","Comma") else name))
            codes=tuple(set(int(k.keycode) for k in result[1])) if result[0] else ()
        except (ValueError,AttributeError,TypeError) as exc:
            status.set_text(str(exc)); return
        expected=source
        for _,e,b in widgets: e.set_sensitive(False); b.set_sensitive(False)
        status.set_text("Comprobando y recargando Hyprland…")
        def worker():
            try: new=shortcuts.update(key,combo,expected,codes); error=None
            except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
                new=expected; error=str(exc)
            def done():
                nonlocal source
                source=new
                for _,e,b in widgets: e.set_sensitive(True); b.set_sensitive(True)
                if error: status.set_text("No se aplicó: "+error)
                else:
                    entry.set_text(shortcuts.entries(source)[key][0])
                    status.set_text("Atajo guardado y verificado. Respaldo en ~/.local/state/envshell/shortcut-editor/.")
                return False
            GLib.idle_add(done)
        threading.Thread(target=worker,daemon=True).start()
    for key,entry,button in widgets:
        button.connect("clicked",save,key,entry)
