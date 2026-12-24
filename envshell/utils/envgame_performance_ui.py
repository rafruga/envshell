"""Native GTK3 EnvGame Performance page, with no background sampler."""
from datetime import datetime
import csv
import math
import shutil
import threading
from gi.repository import Gtk, Gdk, GLib, Pango
from utils import envgame_performance as core

def build_performance(win):
    page=win.page("game-performance","EnvGame Performance",
                  "Overlay y benchmarks locales para tus juegos.")
    profile=win.group(page,"MangoHud")
    available=bool(shutil.which("mangohud"))
    installed=Gtk.Label(label="Disponible" if available else "No instalado",xalign=1)
    win.row(profile,"Motor gráfico","MangoHud · Vulkan y OpenGL",installed)
    def combo(values):
        w=Gtk.ComboBoxText()
        for key,title in values.items():w.append(key,title)
        return w
    preset=combo(core.PRESETS)
    position=combo(core.POSITIONS)
    mode=combo({"normal":"Vulkan / OpenGL","vulkan":"Solo Vulkan"})
    mode.set_active_id("normal")
    font=Gtk.SpinButton.new_with_range(12,32,1)
    opacity=Gtk.SpinButton.new_with_range(0,100,5)
    duration=combo({str(n):f"{n} s" for n in core.DURATIONS})
    win.row(profile,"Perfil","Elegí un perfil distinto para cada juego.",preset)
    win.row(profile,"Posición","",position)
    win.row(profile,"Tamaño de texto","Píxeles",font)
    win.row(profile,"Opacidad del fondo","0–100 %",opacity)
    win.row(profile,"Duración del benchmark","Se detiene automáticamente.",duration)
    win.row(profile,"Método de lanzamiento","Usá el que ya funciona con tu juego.",mode)
    command=Gtk.Entry()
    command.get_style_context().add_class("envgame-command")
    command.set_editable(False)
    command.set_width_chars(25)
    command.set_hexpand(True)
    status=Gtk.Label(xalign=0,wrap=True,selectable=True)
    status.set_margin_start(12);status.set_margin_end(12)
    status.set_margin_bottom(8)
    save=Gtk.Button(label="Guardar y copiar")
    save.get_style_context().add_class("suggested-action")
    win.row(profile,"Aplicar perfil","Copiá el comando a las opciones de lanzamiento de Steam.",save)
    command.set_margin_start(12);command.set_margin_end(12)
    command.set_margin_bottom(8)
    profile.pack_start(command,False,False,0)
    profile.pack_start(status,False,False,0)
    expected=None
    writable=False
    syncing=False
    profile_fields=(position,font,opacity,duration)
    def values():
        return {"position":position.get_active_id(),"font":font.get_value_as_int(),
                "opacity":opacity.get_value_as_int(),"duration":int(duration.get_active_id())}
    def change_command(*_):
        if syncing:return
        try:
            command.set_text(core.launch_options(preset.get_active_id(),mode.get_active_id()=="vulkan"))
        except ValueError as exc:
            command.set_text("");status.set_text(str(exc))
    def load(*_):
        nonlocal expected,writable,syncing
        syncing=True
        try:
            v,expected=core.read_profile(preset.get_active_id())
            writable=True
            legacy = expected is not None and expected == core.render(preset.get_active_id(),v,legacy=True).encode()
            status.set_text("Perfil clásico. Guardá para aplicar Frost." if legacy else "Perfil Frost guardado." if expected is not None else "Sin guardar · estilo Frost.")
        except (OSError,ValueError,TypeError) as exc:
            v=dict(core.DEFAULTS);expected=None;writable=False
            status.set_text(str(exc))
        position.set_active_id(v["position"])
        font.set_value(v["font"])
        opacity.set_value(v["opacity"])
        duration.set_active_id(str(v["duration"]))
        save.set_sensitive(writable and available)
        for field in profile_fields:field.set_sensitive(writable)
        syncing=False
        change_command()
    def modified(*_):
        if not syncing and writable:
            status.set_text("Cambios sin guardar.")
    def apply(*_):
        nonlocal expected
        if not writable or not available:return
        try:
            expected=core.save_profile(preset.get_active_id(),values(),expected)
            change_command()
            clipboard=Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            clipboard.set_text(command.get_text(),-1)
            status.set_text("Guardado y copiado. Pegalo en Steam y reiniciá el juego.")
        except (OSError,ValueError,TypeError) as exc:status.set_text(str(exc))
    preset.connect("changed",load)
    mode.connect("changed",change_command)
    position.connect("changed",modified);duration.connect("changed",modified)
    font.connect("value-changed",modified);opacity.connect("value-changed",modified)
    save.connect("clicked",apply)
    preset.set_active_id("compact")
    capture=win.group(page,"Capturar rendimiento")
    shortcut=Gtk.Label(label="Shift izq. + F2",xalign=1)
    win.row(capture,"Iniciar / detener","Grabá una partida o entrenamiento; no se registra al iniciar el juego.",shortcut)
    win.row(capture,"Mostrar / ocultar","El registro no depende de la visibilidad del overlay.",Gtk.Label(label="Shift der. + F12"))
    folder=Gtk.Button(label="Abrir carpeta")
    def open_folder(*_):
        try:
            root=core.logs_root()
            root.mkdir(parents=True,exist_ok=True,mode=0o700)
            win.open_uri(root.as_uri())
        except (OSError,ValueError) as exc:history_status.set_text(str(exc))
    folder.connect("clicked",open_folder)
    win.row(capture,"Archivos locales","Los CSV se conservan en tu equipo.",folder)

    hist=win.group(page,"Historial y comparación")
    a=Gtk.ComboBoxText();b=Gtk.ComboBoxText()
    a.set_size_request(240,-1);b.set_size_request(240,-1)
    for selector in (a,b):
        for renderer in selector.get_cells():
            if isinstance(renderer,Gtk.CellRendererText):
                renderer.set_property("ellipsize",Pango.EllipsizeMode.END)
                renderer.set_property("max-width-chars",30)
    win.row(hist,"Captura A","Referencia",a)
    win.row(hist,"Captura B","Comparación opcional",b)
    actions=Gtk.Box(spacing=6)
    refresh_button=Gtk.Button(label="Actualizar")
    analyze_button=Gtk.Button(label="Analizar")
    actions.pack_start(refresh_button,False,False,0)
    actions.pack_start(analyze_button,False,False,0)
    win.row(hist,"Benchmarks","Hasta 40 registros recientes.",actions)
    history_status=Gtk.Label(xalign=0,wrap=True,selectable=True)
    history_status.set_margin_start(12);history_status.set_margin_end(12);history_status.set_margin_bottom(8)
    hist.pack_start(history_status,False,False,0)
    grid=Gtk.Grid(column_spacing=12,row_spacing=8)
    grid.set_margin_start(12);grid.set_margin_end(12);grid.set_margin_top(8);grid.set_margin_bottom(12)
    labels={}
    for i,caption in enumerate(("Métrica","A","B")):
        w=Gtk.Label(label=caption,xalign=0 if i==0 else 1)
        w.get_style_context().add_class("row-title")
        grid.attach(w,i,0,1,1)
    fields=(
        ("average","FPS medios"),("low1","1 % low"),("p99","P99 frametime"),("max_ms","Pico frametime"),
        ("gpu_mean","Carga GPU"),("cpu_mean","Carga CPU"),("gpu_max_temp","Pico GPU"),
        ("cpu_max_temp","Pico CPU"),("vram_peak","VRAM pico"),("ram_peak","RAM pico"))
    for row,(key,title) in enumerate(fields,1):
        lab=Gtk.Label(label=title,xalign=0)
        lab.get_style_context().add_class("envgame-metric-key")
        lab.set_hexpand(True)
        grid.attach(lab,0,row,1,1)
        for col in (1,2):
            val=Gtk.Label(label="—",xalign=1,selectable=True)
            val.get_style_context().add_class("envgame-metric")
            if key in ("average","low1","p99"):
                val.get_style_context().add_class("envgame-metric-main")
            grid.attach(val,col,row,1,1);labels[(key,col)]=val
    hist.pack_start(grid,False,False,0)
    graph=Gtk.DrawingArea()
    graph.get_style_context().add_class("envgame-graph")
    graph.set_size_request(-1,148)
    graph.set_margin_start(12);graph.set_margin_end(12);graph.set_margin_bottom(8)
    hist.pack_start(graph,False,False,0)
    desc=Gtk.Label(label="Picos de frametime por tramo · A azul hielo / B violeta · progreso relativo",xalign=0,wrap=True)
    desc.get_style_context().add_class("muted")
    desc.set_margin_start(12);desc.set_margin_end(12);desc.set_margin_bottom(8)
    hist.pack_start(desc,False,False,0)

    logs=[]
    pair=(None,None)
    busy=False;closed=False;started=False
    def draw(widget,cr):
        w=widget.get_allocated_width();h=widget.get_allocated_height()
        if w<90 or h<50:return False
        ctx=widget.get_style_context()
        Gtk.render_background(ctx,cr,0,0,w,h)
        Gtk.render_frame(ctx,cr,0,0,w,h)
        left,right,top,bottom=46,w-14,16,h-24
        datasets=[s.peaks for s in pair if s]
        bound=max([16.667]+[max(p) for p in datasets if p])
        # Scale in milliseconds; retain outliers in the peak series.
        scale=max(5,math.ceil(bound/5)*5)
        cr.set_line_width(1)
        for fraction in (0,.5,1):
            y=bottom-(bottom-top)*fraction
            cr.set_source_rgba(.65,.70,.78,.20)
            cr.move_to(left,y);cr.line_to(right,y);cr.stroke()
            fg=widget.get_style_context().get_color(Gtk.StateFlags.NORMAL)
            cr.set_source_rgba(fg.red,fg.green,fg.blue,.75)
            cr.set_font_size(10);cr.move_to(0,y+4);cr.show_text(f"{scale*fraction:g}")
        for i,s in enumerate(pair):
            if not s or not s.peaks:continue
            color=(.66,.77,.90) if i==0 else (.79,.66,.92)
            cr.set_source_rgba(*color,.95);cr.set_line_width(1.5)
            for j,peak in enumerate(s.peaks):
                x=left+(right-left)*j/max(1,len(s.peaks)-1)
                y=bottom-(bottom-top)*peak/scale
                if j==0:cr.move_to(x,y)
                else:cr.line_to(x,y)
            cr.stroke()
        return False
    graph.connect("draw",draw)
    def set_busy(value):
        nonlocal busy
        busy=value
        refresh_button.set_sensitive(not value)
        analyze_button.set_sensitive(not value and bool(logs))
        a.set_sensitive(not value);b.set_sensitive(not value)
    def clear(*_):
        nonlocal pair
        pair=(None,None)
        for value in labels.values():value.set_text("—")
        graph.queue_draw()
    def fmt(key,s):
        if s is None:return "—"
        if key=="low1" and not s.complete:return "—"
        n=getattr(s,key)
        if n is None:return "—"
        suffix=(" ms" if key in ("p99","max_ms") else " %" if key.endswith("_mean")
                else " °C" if key.endswith("_temp") else " GB" if key in ("vram_peak","ram_peak") else "")
        return f"{n:.1f}{suffix}"+(" †" if key=="average" and not s.complete else "")
    def show_result(values):
        nonlocal pair
        pair=values
        for (key,col),widget in labels.items():widget.set_text(fmt(key,pair[col-1]))
        details=[]
        for i,s in enumerate(pair):
            if s:
                details.append(f"{'AB'[i]}: {s.frames:,} frames · {s.seconds:.1f} s de frames"+
                               ("" if s.complete else " · † promedio estimado; cobertura por frame no verificada"))
        if pair[0] and pair[1] and pair[0].complete and pair[1].complete:
            delta=100*(pair[1].average/pair[0].average-1)
            details.append(f"B vs. A: {delta:+.1f} % de FPS medios")
        history_status.set_text("\n".join(details))
        graph.queue_draw()
    def run(worker,done):
        if busy or closed:return
        set_busy(True)
        def task():
            try: value,error=worker(),None
            except (OSError,ValueError,TypeError,csv.Error) as exc:value,error=None,str(exc)
            except Exception as exc:value,error=None,type(exc).__name__
            def deliver():
                if not closed:
                    set_busy(False)
                    if error:history_status.set_text(error)
                    else:done(value)
                return False
            GLib.idle_add(deliver)
        threading.Thread(target=task,daemon=True).start()
    def loaded(items):
        nonlocal logs
        logs=items
        a.remove_all(); b.remove_all()
        b.append("none","Sin comparación")
        for i,log in enumerate(logs):
            stamp=datetime.fromtimestamp(log.mtime).strftime("%d/%m %H:%M")
            name=log.path.stem
            if len(name)>35:name=name[:32]+"…"
            caption=f"{stamp} · {core.PRESETS[log.preset]} · {name}"
            a.append(str(i),caption);b.append(str(i),caption)
        if logs:a.set_active(0)
        b.set_active_id("none")
        set_busy(False);clear()
        history_status.set_text(f"{len(logs)} capturas disponibles." if logs else "Todavía no hay capturas. Guardá un perfil y grabá con Shift izq. + F2.")
    def refresh(*_):
        if busy:return
        clear();history_status.set_text("Leyendo historial…")
        run(core.recent_logs,loaded)
    def analyze(*_):
        if busy or not logs:return
        ai=a.get_active_id();bi=b.get_active_id()
        if ai is None:return
        if ai==bi:history_status.set_text("Elegí dos capturas distintas.");return
        selected=(logs[int(ai)],None if bi in (None,"none") else logs[int(bi)])
        clear();history_status.set_text("Analizando frames…")
        run(lambda:tuple(core.analyze(x) if x else None for x in selected),show_result)
    def selection_changed(*_):
        clear()
        if logs and not busy:
            history_status.set_text("Seleccioná las capturas y pulsá Analizar.")
    a.connect("changed",selection_changed);b.connect("changed",selection_changed)
    refresh_button.connect("clicked",refresh);analyze_button.connect("clicked",analyze)
    set_busy(False)
    history_status.set_text("Abrí el historial para ver las capturas guardadas.")
    def on_map(*_):
        nonlocal started
        if not started:started=True;refresh()
    page.connect("map",on_map)
    def close(*_):
        nonlocal closed
        closed=True
    win.connect("destroy",close)
