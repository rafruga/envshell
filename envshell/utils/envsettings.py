"""Native GTK preferences for the customized EnvShell."""
# Direct execution places utils/ on sys.path before the standard library.
# Keep the local utils.socket importable as utils.socket, never as bare socket.
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UTILS = ROOT / "utils"
sys.path[:] = [entry for entry in sys.path if Path(entry or ".").resolve() != UTILS]
if not __package__:
    sys.path.insert(0, str(ROOT))

import json
import platform
import subprocess
import threading
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, Gio, GLib
from utils import settings_store as store
from utils.appearance_editor import AppearanceEditor
from utils.personalization_ui import build_personalization
from utils.app_scope import spawn_scoped
from utils.envgame_settings import build_game_settings
from utils.desktop_settings import build_display_controls, build_capture_page
from utils.envgame_performance_ui import build_performance

PAGES = [
    ("appearance", "preferences-desktop-appearance-symbolic", "Apariencia"),
    ("panel", "view-list-symbolic", "Barra superior"),
    ("dock", "view-grid-symbolic", "Dock"),
    ("lock", "system-lock-screen-symbolic", "Pantalla de bloqueo"),
    ("display", "video-display-symbolic", "Pantalla y fondos"),
    ("capture", "camera-video-symbolic", "EnvCapture"),
    ("personalization", "preferences-desktop-keyboard-shortcuts-symbolic", "Personalización"),
    ("game", "input-gaming-symbolic", "EnvGame"),
    ("game-performance", "utilities-system-monitor-symbolic", "Rendimiento"),
    ("about", "help-about-symbolic", "Acerca de EnvShell"),
]

def css(widget, name):
    widget.get_style_context().add_class(name)
    return widget

def label(text, style="", wrap=False):
    w = Gtk.Label(label=text, xalign=0)
    w.set_line_wrap(wrap)
    if style: css(w,style)
    return w

def run_async(argv, done):
    def worker():
        try:
            p = subprocess.run(argv, capture_output=True,text=True,timeout=3,check=True)
            value, error = p.stdout, None
        except (OSError, subprocess.SubprocessError) as exc:
            value,error = "",str(exc)
        GLib.idle_add(done,value,error)
    threading.Thread(target=worker,daemon=True).start()

def compiled():
    for file in (ROOT/"config/latest_compiled_config.json",):
        try:
            obj=json.loads(file.read_text(encoding="utf-8"))
            if isinstance(obj,dict): return obj
        except (OSError,ValueError): pass
    try:
        import tomllib
        with (ROOT/"config/default_config.toml").open("rb") as f: return tomllib.load(f)
    except (OSError,ValueError): return {}

class SettingsWindow(Gtk.ApplicationWindow):
    def __init__(self,app):
        super().__init__(application=app,title="EnvSettings")
        self.set_default_size(850,580)
        self.set_size_request(650,450)
        self.set_role("envshell-settings")
        visual = self.get_screen().get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)
        css(self,"settings-window")
        self.config = compiled()
        if self.config.get("General", {}).get("transparency") is False:
            css(self,"opaque")
        self.load_error = None
        try:
            self.saved = store.read()
        except (OSError,ValueError) as exc:
            self.saved={}
            self.load_error=str(exc)
        self.initial = store.effective(self.config,self.saved)
        self.values = dict(self.initial)
        self.widgets = {}
        self.syncing=False
        main = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.add(main)
        sidebar=css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=8),"settings-sidebar")
        sidebar.set_size_request(220,-1)
        main.pack_start(sidebar,False,False,0)
        brand=css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=3),"settings-brand")
        brand.pack_start(label("EnvSettings","brand-title"),False,False,0)
        brand.pack_start(label("Preferencias de EnvShell","muted"),False,False,0)
        sidebar.pack_start(brand,False,False,0)
        self.nav=css(Gtk.ListBox(),"settings-nav")
        self.nav.set_selection_mode(Gtk.SelectionMode.SINGLE)
        for key,icon,title in PAGES:
            row=Gtk.ListBoxRow()
            row.page_id=key
            box=Gtk.Box(spacing=10)
            box.pack_start(Gtk.Image.new_from_icon_name(icon,Gtk.IconSize.MENU),False,False,0)
            box.pack_start(label(title),True,True,0)
            row.add(box)
            self.nav.add(row)
        nav_scroll=Gtk.ScrolledWindow()
        nav_scroll.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
        nav_scroll.add(self.nav)
        sidebar.pack_start(nav_scroll,True,True,0)
        sidebar.pack_end(label("EnvShell · CachyOS","sidebar-footer"),False,False,0)
        body=css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=0),"settings-body")
        main.pack_start(body,True,True,0)
        self.stack=Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(120)
        body.pack_start(self.stack,True,True,0)
        self.appearance=AppearanceEditor(self, self.config.get("General", {}).get("transparency") is not False)
        self.build_panel()
        self.build_dock()
        self.build_lock()
        build_personalization(self)
        self.build_display()
        build_capture_page(self)
        build_game_settings(self, run_async)
        build_performance(self)
        self.build_about()
        self.nav.connect("row-selected",lambda _,r:self.stack.set_visible_child_name(r.page_id) if r else None)
        self.nav.select_row(self.nav.get_row_at_index(0))
        footer=css(Gtk.Box(spacing=9),"settings-footer")
        body.pack_end(footer,False,False,0)
        self.status=label("La apariencia se aplica al guardar; el comportamiento de barra y dock requiere reinicio.", "muted",True)
        footer.pack_start(self.status,True,True,0)
        self.discard=Gtk.Button(label="Descartar")
        self.discard.connect("clicked",self.on_discard)
        footer.pack_start(self.discard,False,False,0)
        self.save=css(Gtk.Button(label="Guardar cambios"),"primary")
        self.save.connect("clicked",self.on_save)
        footer.pack_start(self.save,False,False,0)
        self.connect("delete-event",self.on_close)
        if self.load_error:
            self.status.set_text("No se pudo leer la configuración: "+self.load_error)
        self.refresh_buttons()

    def page(self,key,title,description=None):
        scroll=Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
        content=css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=14),"settings-page")
        content.pack_start(label(title,"page-title"),False,False,0)
        if description: content.pack_start(label(description,"muted",True),False,False,0)
        scroll.add(content)
        self.stack.add_named(scroll,key)
        return content

    def group(self,page,title):
        page.pack_start(label(title,"group-title"),False,False,0)
        card=css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL),"settings-card")
        page.pack_start(card,False,False,0)
        return card

    def row(self,card,title,description,widget):
        if card.get_children(): card.pack_start(css(Gtk.Separator(),"settings-divider"),False,False,0)
        row=css(Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,spacing=15),"settings-row")
        text=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=3)
        text.pack_start(label(title,"row-title",True),False,False,0)
        if description: text.pack_start(label(description,"muted",True),False,False,0)
        row.pack_start(text,True,True,0)
        widget.set_valign(Gtk.Align.CENTER)
        row.pack_end(widget,False,False,0)
        card.pack_start(row,False,False,0)

    def toggle(self,card,key,title,description=""):
        w=Gtk.Switch()
        w.set_active(self.values[key])
        self.widgets[key]=w
        w.connect("notify::active",lambda switch,_: self.change(key,switch.get_active()))
        self.row(card,title,description,w)

    def number(self,card,key,title,description,step,digits):
        lo,hi=store.SCHEMA[key][1]
        adj=Gtk.Adjustment(value=self.values[key],lower=lo,upper=hi,step_increment=step,page_increment=step*5,page_size=0)
        w=Gtk.SpinButton(adjustment=adj,digits=digits)
        w.set_numeric(True)
        self.widgets[key]=w
        w.connect("value-changed",lambda spin:self.change(key,spin.get_value_as_int() if digits==0 else round(spin.get_value(),digits)))
        self.row(card,title,description,w)

    def date(self,card):
        combo=Gtk.ComboBoxText()
        for key,preview in store.DATE_FORMATS.items(): combo.append(key,preview)
        combo.set_active_id(self.values["Panel.date-format"])
        self.widgets["Panel.date-format"]=combo
        combo.connect("changed",lambda widget:self.change("Panel.date-format",widget.get_active_id()) if widget.get_active_id() else None)
        self.row(card,"Formato del reloj","Hora y fecha de la barra",combo)

    def button(self,card,title,description,button_text,callback):
        b=Gtk.Button(label=button_text)
        b.connect("clicked",callback)
        self.row(card,title,description,b)

    def build_panel(self):
        p=self.page("panel","Barra superior","Elegí los indicadores y accesos que querés ver.")
        g=self.group(p,"Indicadores")
        self.toggle(g,"Panel.Widgets.system-tray.enable","Bandeja del sistema","Iconos de aplicaciones en segundo plano.")
        self.toggle(g,"Panel.Widgets.system-tray.expandable","Bandeja compacta","Hasta seis iconos y menú para ver el resto.")
        self.toggle(g,"Panel.Widgets.wifi.enable","Red","Indicador de conexión a Internet.")
        self.toggle(g,"Panel.Widgets.bluetooth.enable","Bluetooth")
        self.toggle(g,"Panel.Widgets.search.enable","Búsqueda","Acceso a EnvLight.")
        g=self.group(p,"Barra y reloj")
        self.toggle(g,"Panel.Widgets.global-title.enable","Nombre de aplicación")
        self.toggle(g,"Panel.Widgets.global-menu.enable","Menú de aplicación")
        self.toggle(g,"Panel.Widgets.date.enable","Mostrar reloj")
        self.date(g)
        g=self.group(p,"Notch")
        combo=Gtk.ComboBoxText()
        for key,title in (("hide","Ocultar"),("osd","Solo OSD"),("always","Siempre visible")):
            combo.append(key,title)
        combo.set_active_id(self.values["Notch.fullscreen-mode"])
        self.widgets["Notch.fullscreen-mode"]=combo
        combo.connect("changed",lambda widget:self.change("Notch.fullscreen-mode",widget.get_active_id()) if widget.get_active_id() else None)
        self.row(g,"Pantalla completa","No afecta ventanas maximizadas. El indicador de grabación se conserva.",combo)

    def build_dock(self):
        p=self.page("dock","Dock","Ajustá el tamaño y el comportamiento de ocultamiento.")
        g=self.group(p,"Interacción")
        self.toggle(g,"Dock.magnification","Magnificación","Amplía los iconos al pasar el cursor.")
        self.toggle(g,"Dock.autohide","Ocultamiento automático")
        self.toggle(g,"Dock.show-on-workspace","Mostrar cuando no estorba","Conserva el dock visible si no solapa ventanas.")
        self.toggle(g,"Dock.hide-on-fullscreen","Ocultar en pantalla completa")
        self.number(g,"Dock.lazy-time","Espera de ocultamiento (ms)","Tiempo antes de ocultar.",100,0)
        g=self.group(p,"Tamaño")
        self.number(g,"Dock.size","Escala de iconos","1,0 corresponde al tamaño original.",0.1,1)

    def build_lock(self):
        p=self.page("lock","Pantalla de bloqueo","Preferencias de Horizon Lock. No modifican la autenticación.")
        g=self.group(p,"Interacción")
        self.toggle(g,"Lock.hide-cursor","Ocultar cursor durante el bloqueo","La sesión permanece protegida aunque el cursor sea visible.")
        g=self.group(p,"Perfil")
        self.button(g,"Avatar de usuario","avatar.png o avatar.jpg en la carpeta de EnvShell.","Abrir carpeta",self.open_profile)
        self.button(g,"Bloquear pantalla","Guardá primero los cambios pendientes.","Bloquear",self.lock_now)

    def build_display(self):
        p=self.page("display","Pantalla y fondos")
        g=self.group(p,"Pantallas conectadas")
        self.monitor_label=label("Consultando Hyprland…","muted",True)
        css(self.monitor_label,"monitor-info")
        g.pack_start(self.monitor_label,False,False,0)
        run_async(["hyprctl","-j","monitors"],self.monitor_result)
        build_display_controls(self,p)
        g=self.group(p,"Personalización")
        self.button(g,"Fondo de pantalla","Abrí el selector de imágenes de EnvLight.","Elegir fondo",lambda *_:self.bus("ToggleWallpapers"))
        self.button(g,"Brillo y audio","Accedé al centro de control existente.","Abrir controles",lambda *_:self.bus("ToggleControlCenter"))

    def build_about(self):
        p=self.page("about","Acerca de EnvShell")
        g=self.group(p,"Sistema")
        for title,text in (("EnvSettings","2.0 · Apariencia y configuración"),("Sistema operativo",platform.system()+" · "+platform.release()),("Arquitectura",platform.machine())):
            self.row(g,title,"",label(text,"muted",True))
        g=self.group(p,"Archivos")
        self.button(g,"Preferencias de EnvSettings","Los TOML originales se mantienen intactos.","Abrir carpeta",self.open_profile)
        self.button(g,"Código original","Proyecto de Enviction.","Repositorio",lambda *_:self.open_uri("https://github.com/E3nviction/envshell"))

    def monitor_result(self,raw,error):
        try:
            monitors=json.loads(raw) if not error else []
            texts=[]
            for m in monitors:
                hz=float(m.get("refreshRate",0))
                texts.append(f'{m.get("model") or m.get("name","Pantalla")} · {m.get("name","")}\n{m.get("width","?")} × {m.get("height","?")} · {hz:.2f} Hz · Escala {m.get("scale","?")}')
            self.monitor_label.set_text("\n\n".join(texts) or "No se pudo consultar el monitor activo.")
        except (ValueError,TypeError,AttributeError):
            self.monitor_label.set_text("No se pudo interpretar la información de Hyprland.")
        return False

    def open_uri(self,uri):
        try: spawn_scoped(["gio", "open", uri])
        except (OSError, ValueError) as exc: self.status.set_text(str(exc))

    def open_profile(self,*_):
        try:
            store.directory().mkdir(parents=True,exist_ok=True)
            self.open_uri(store.directory().as_uri())
        except OSError as exc: self.status.set_text(str(exc))

    def lock_now(self,*_):
        if self.values!=self.initial or self.appearance.dirty:
            self.status.set_text("Guardá o descartá los cambios antes de bloquear.")
            return
        self.launch([sys.executable,str(ROOT/"utils/session_actions.py"),"lock"])

    def launch(self,argv):
        try: subprocess.Popen(argv,start_new_session=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        except OSError as exc: self.status.set_text(str(exc))

    def bus(self,method):
        def done(_,error):
            if error: self.status.set_text("El panel de EnvShell debe estar ejecutándose.")
            return False
        run_async(["busctl","--user","call","org.envshell.Panel","/org/envshell/Panel","org.envshell.Panel",method],done)

    def change(self,key,val):
        if self.syncing: return
        self.values[key]=store.validate(key,val)
        self.refresh_buttons()

    def refresh_buttons(self):
        regular_dirty=self.values!=self.initial
        appearance_dirty=self.appearance.dirty
        self.save.set_sensitive((regular_dirty or appearance_dirty)
                                and not (regular_dirty and self.load_error)
                                and not (appearance_dirty and (self.appearance.error or self.appearance.preview_error)))
        self.discard.set_sensitive(regular_dirty or appearance_dirty)

    def on_discard(self,*_):
        self.syncing=True
        self.values=dict(self.initial)
        try:
            for k,w in self.widgets.items():
                v=self.values[k]
                if isinstance(w,Gtk.Switch): w.set_active(v)
                elif isinstance(w,Gtk.ComboBoxText): w.set_active_id(v)
                else: w.set_value(v)
        finally: self.syncing=False
        self.appearance.discard()
        self.refresh_buttons()
        self.status.set_text("Cambios descartados." if not self.load_error else self.load_error)

    def on_save(self,*_):
        changes={k:v for k,v in self.values.items() if v!=self.initial[k]}
        appearance_dirty=self.appearance.dirty
        if not changes and not appearance_dirty: return
        if changes and self.load_error:
            self.status.set_text("No se guardó: "+self.load_error)
            return
        try:
            # Preflight both independent stores before doing any write.
            if appearance_dirty: self.appearance.preflight()
            if changes and store.read()!=self.saved:
                raise ValueError("Las preferencias cambiaron en otra ventana. Reabrí EnvSettings.")
        except (OSError,ValueError) as exc:
            self.status.set_text("No se guardó: "+str(exc))
            return
        if changes:
            try:
                new={**self.saved,**changes}
                store.write(new,self.saved)
            except (OSError,ValueError) as exc:
                self.status.set_text("No se guardó: "+str(exc))
                return
            self.saved=new
            self.initial=dict(self.values)
        if appearance_dirty:
            try:
                self.appearance.save()
            except (OSError,ValueError) as exc:
                self.refresh_buttons()
                prefix="Preferencias guardadas; apariencia pendiente. " if changes else "No se guardó la apariencia. "
                self.status.set_text(prefix+str(exc))
                return
        self.refresh_buttons()
        messages=[]
        if appearance_dirty:
            messages.append("Apariencia guardada; se actualizará el escritorio.")
        parts=[]
        if any(k.startswith(("Panel.","Notch.")) for k in changes): parts.append("panel")
        if any(k.startswith("Dock.") for k in changes): parts.append("dock")
        if parts: messages.append("Reiniciá "+ " y ".join(parts)+" para los ajustes de comportamiento.")
        if any(k.startswith("Lock.") for k in changes): messages.append("Bloqueo: se aplicará al bloquear de nuevo.")
        self.status.set_text(" ".join(messages) or "Cambios guardados.")

    def on_close(self,*_):
        if self.values==self.initial and not self.appearance.dirty: return False
        d=Gtk.MessageDialog(transient_for=self,modal=True,message_type=Gtk.MessageType.QUESTION,
                            buttons=Gtk.ButtonsType.NONE,text="¿Descartar cambios sin guardar?")
        d.add_button("Volver",Gtk.ResponseType.CANCEL)
        d.add_button("Descartar",Gtk.ResponseType.ACCEPT)
        result=d.run()
        d.destroy()
        return result!=Gtk.ResponseType.ACCEPT

class SettingsApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="org.envshell.Settings",
                         flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.win=None
    def do_command_line(self, command_line):
        args=command_line.get_arguments()[1:]
        page=None
        if args:
            if len(args)==2 and args[0]=="--page" and args[1] in {key for key,_,_ in PAGES}:
                page=args[1]
            elif args in (["--help"],["-h"]):
                command_line.print_literal("EnvSettings [--page "+ "|".join(key for key,_,_ in PAGES)+"]\n")
                return 0
            else:
                command_line.printerr_literal("Uso: EnvSettings [--page NOMBRE]\n")
                return 2
        self.activate()
        if page and self.win is not None:
            for row in self.win.nav.get_children():
                if row.page_id==page:
                    self.win.nav.select_row(row)
                    break
        return 0

    def do_activate(self):
        if self.win is None:
            provider=Gtk.CssProvider()
            provider.load_from_path(str(Path(__file__).with_name("envsettings.css")))
            Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(),provider,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            harmony=Gtk.CssProvider()
            harmony.load_from_path(str(ROOT/"styles/envshell-harmony.css"))
            Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(),harmony,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
            self.win=SettingsWindow(self)
            self.win.connect("destroy",lambda *_:setattr(self,"win",None))
            self.win.show_all()
        self.win.present()

if __name__=="__main__":
    raise SystemExit(SettingsApp().run(sys.argv))
