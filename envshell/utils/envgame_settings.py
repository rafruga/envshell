"""EnvSettings page; session controls and independent persistent game profile."""
from gi.repository import Gtk, Pango
from utils.envgame_view import status as game_status, effects, image, style
from utils.envgame_core import read_profile,write_profile,validate_profile,DEFAULTS
from utils.envgame_bus import NAME,PATH,GameClient,game_state

def build_game_settings(win, run_async):
    p=win.page("game","EnvGame","Modo de juego que se activa y revierte sin cambiar tu escritorio.")
    status_group=win.group(p,"Sesión")
    status=Gtk.Label(xalign=0,wrap=True)
    status.set_max_width_chars(30)
    status.set_ellipsize(Pango.EllipsizeMode.END)
    badge=style(image("input-gaming-symbolic",24),"envgame-status-icon")
    status_row=Gtk.Box(spacing=8)
    status_row.pack_start(badge,False,False,0)
    status_row.pack_start(status,True,True,0)
    win.row(status_group,"Estado de juego","",status_row)
    controls=style(Gtk.Box(spacing=4,homogeneous=True),"envgame-modes")
    buttons=[]
    closed=False
    command=["busctl","--user","--timeout=3s","call",NAME,PATH,NAME]
    result=Gtk.Label(xalign=0,wrap=True)
    def done(_value,error):
        if not closed:
            result.set_text("Panel no disponible o perfil inválido." if error else "Listo.")
        return False
    for mode,caption in (("auto","Auto"),("on","Activar"),("off","Desactivar")):
        button=Gtk.Button(label=caption)
        button.connect("clicked",lambda *_args,m=mode:run_async(command+["SetMode","s",m],done))
        controls.pack_start(button,False,False,0)
        buttons.append((mode,button))
    win.row(status_group,"Modo","Solo para esta sesión",controls)
    effect_labels=[]
    for title, value in effects(game_state.state):
        widget=style(Gtk.Label(label=value,xalign=1),"row-title")
        win.row(status_group,title,"",widget)
        effect_labels.append(widget)
    def refresh(*_):
        s=game_state.state
        status.set_text(game_status(s)+" · "+s.reason)
        status.set_tooltip_text(status.get_text()+((" · "+s.game) if s.game else ""))
        context=badge.get_style_context()
        (context.add_class if s.active else context.remove_class)("envgame-live")
        for (_,value),widget in zip(effects(s),effect_labels):
            widget.set_text(value)
        for mode,button in buttons:
            context=button.get_style_context()
            if mode==s.mode:context.add_class("suggested-action")
            else:context.remove_class("suggested-action")
    client=GameClient()
    handler=game_state.connect("changed",refresh)
    def destroy(*_):
        nonlocal closed
        closed=True
        game_state.disconnect(handler)
        client.stop()
    win.connect("destroy",destroy)
    refresh()

    profile_group=win.group(p,"Preferencias de juego")
    loaded=True
    try: profile=read_profile()
    except (OSError,ValueError):
        profile=validate_profile({})
        loaded=False
    switches={}
    for key,title,detail in (
        ("steam_auto","Detectar juegos de Steam","Reconoce las clases steam_app_ID al enfocarlas."),
        ("quiet","Silenciar avisos","Los avisos urgentes siguen visibles si No molestar manual está desactivado."),
        ("hide_dock","Ocultar el Dock","Sin activación por el borde mientras EnvGame esté activo."),
        ("reduce_motion","Pausar visualizador","Detiene CAVA y el repintado de la onda del notch.")):
        switch=Gtk.Switch()
        switch.set_active(profile[key])
        switches[key]=switch
        win.row(profile_group,title,detail,switch)
    classes=Gtk.TextView()
    classes.set_wrap_mode(Gtk.WrapMode.CHAR)
    classes.get_buffer().set_text("\n".join(profile["classes"]))
    scroll=Gtk.ScrolledWindow()
    scroll.set_size_request(180,90)
    scroll.add(classes)
    win.row(profile_group,"Otros juegos","Una clase exacta por línea (class o initialClass de Hyprland).",scroll)
    def apply(*_):
        nonlocal profile
        if not loaded:return
        try:
            b=classes.get_buffer()
            values={k:w.get_active() for k,w in switches.items()}
            values["classes"]=[line.strip() for line in b.get_text(b.get_start_iter(),b.get_end_iter(),True).splitlines() if line.strip()]
            if read_profile()!=profile:
                raise ValueError("El perfil cambió fuera de EnvSettings. Reabrí esta ventana.")
            write_profile(values)
            profile=validate_profile(values)
            result.set_text("Perfil guardado. Aplicando…")
            run_async(command+["Reload"],done)
        except (OSError,ValueError) as exc:
            result.set_text(str(exc))
    save=Gtk.Button(label="Aplicar perfil")
    save.set_sensitive(loaded)
    save.connect("clicked",apply)
    win.row(profile_group,"Guardar perfil","Se aplica en vivo; es independiente del botón general Guardar cambios.",save)
    if not loaded:
        result.set_text("game.json inválido: corregilo manualmente. No se sobrescribirá.")
    p.pack_start(result,False,False,0)
    performance=win.group(p,"Rendimiento")
    open_performance=Gtk.Button(label="Abrir rendimiento")
    def go(*_):
        for row in win.nav.get_children():
            if row.page_id=="game-performance":
                win.nav.select_row(row)
                break
    open_performance.connect("clicked",go)
    win.row(performance,"MangoHud","Overlay y benchmarks. No modifica Ananicy ni el gobernador de CPU.",open_performance)
