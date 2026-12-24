"""EnvSettings appearance page with unsaved preview and independent persistence."""
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from utils import appearance_store as store
from utils.appearance_runtime import AppearanceProvider
from utils.visual_profiles import choose as choose_profile

class AppearanceEditor:
    def __init__(self, window, transparent):
        self.window = window
        self.transparent = transparent
        self.error = None
        self.preview_error = None
        self.syncing = False
        self.widgets = {}
        self.provider = AppearanceProvider(window.get_screen())
        try:
            self.initial = store.read()
        except (OSError, ValueError) as exc:
            self.initial = store.DEFAULTS.copy()
            self.error = str(exc)
        self.values = self.initial.copy()
        window.connect("destroy", lambda *_: self.provider.close())
        self.build()
        self.preview()

    @property
    def dirty(self):
        return self.values != self.initial

    def build(self):
        w = self.window
        p = w.page("appearance", "Apariencia", "Personalizá EnvShell. Los cambios de esta página se previsualizan en EnvSettings y se aplican al escritorio al guardar.")
        g = w.group(p, "Material")
        self.preset = Gtk.ComboBoxText()
        for key, name in store.PRESET_LABELS.items():
            self.preset.append(key, name)
        self.preset.append("custom", "Personalizado")
        self.preset.set_active_id(self.preset_id())
        self.preset.connect("changed", self.choose_preset)
        w.row(g, "Estilo de cristal", "Un preset ajusta el fondo y las tarjetas de control.", self.preset)
        for key, (title, _) in store.SURFACES.items():
            options = {str(n): ("Actual" if n == 0 else f"{n}%") for n in store.opacity_options(key)}
            self.choice(g, key, title, options, as_int=True,
                        description="Intensidad del tinte oscuro interior." if key == "control_cards" else "")
            self.widgets[key].set_sensitive(self.transparent and not self.error)
        self.preset.set_sensitive(self.transparent and not self.error)
        if not self.transparent:
            message = Gtk.Label(label="La configuración general tiene la transparencia desactivada. Se respetará ese modo.", xalign=0)
            message.set_line_wrap(True)
            message.get_style_context().add_class("muted")
            p.pack_start(message, False, False, 0)

        g = w.group(p, "Color y tipografía")
        self.choice(g, "accent", "Color de acento", {k: v[0] for k,v in store.ACCENTS.items()},
                    description="Controles activos y selección; no cambia los iconos de aplicaciones.")
        self.choice(g, "font", "Familia tipográfica", store.FONTS,
                    description="Usa las fuentes instaladas, con alternativas seguras.")
        self.choice(g, "text_scale", "Escala de texto",
                    {str(n): f"{n}%" + (" · Actual" if n == 100 else "") for n in store.SCALES},
                    as_int=True)
        g = w.group(p, "Movimiento")
        self.choice(g, "motion", "Microtransiciones", {k: v[0] for k,v in store.MOTIONS.items()},
                    description="No modifica el notch, la magnificación ni el selector 3D.")
        g = w.group(p, "Perfiles visuales")
        w.button(g, "Exportar perfil", "Guarda colores, opacidades, tipografía y movimiento en JSON.", "Exportar", lambda *_: choose_profile(self, True))
        w.button(g, "Importar perfil", "Carga un perfil como vista previa, sin aplicarlo hasta guardar.", "Importar", lambda *_: choose_profile(self, False))
        g = w.group(p, "Restauración")
        w.button(g, "Apariencia aprobada", "Recupera el CSS original y personal al guardar.",
                 "Restaurar", self.reset)
        if self.error:
            message = Gtk.Label(label="No se pudo leer appearance.json: " + self.error, xalign=0)
            message.set_line_wrap(True)
            p.pack_start(message, False, False, 0)
            p.set_sensitive(False)

    def choice(self, group, key, title, options, as_int=False, description=""):
        combo = Gtk.ComboBoxText()
        for k, name in options.items():
            combo.append(k, name)
        combo.set_active_id(str(self.values[key]))
        combo.connect("changed", self.choose, key, as_int)
        self.widgets[key] = combo
        self.window.row(group, title, description, combo)

    def choose(self, widget, key, as_int):
        if self.syncing or self.error:
            return
        selected = widget.get_active_id()
        if selected is None:
            return
        self.values[key] = int(selected) if as_int else selected
        if key in store.SURFACES:
            self.sync()
        self.changed()

    def preset_id(self):
        material = {key: self.values[key] for key in store.SURFACES}
        for key, candidate in store.PRESETS.items():
            if material == candidate:
                return key
        return "custom"

    def choose_preset(self, widget):
        if self.syncing or self.error:
            return
        preset = widget.get_active_id()
        if preset not in store.PRESETS:
            self.sync()
            return
        self.values.update(store.PRESETS[preset])
        self.sync()
        self.changed()

    def sync(self):
        self.syncing = True
        try:
            for key, widget in self.widgets.items():
                widget.set_active_id(str(self.values[key]))
            self.preset.set_active_id(self.preset_id())
        finally:
            self.syncing = False

    def preview(self):
        try:
            self.provider.update(self.values, self.transparent)
            self.preview_error = None
        except (OSError, ValueError, GLib.Error) as exc:
            self.preview_error = str(exc)

    def changed(self):
        self.preview()
        self.window.refresh_buttons()
        if self.preview_error:
            self.window.status.set_text("Vista previa no disponible: " + self.preview_error)
        elif self.dirty:
            self.window.status.set_text("Vista previa local · Guardá para aplicar al escritorio.")
        else:
            self.window.status.set_text("Apariencia sin cambios pendientes.")

    def reset(self, *_):
        if self.error:
            return
        self.values = store.DEFAULTS.copy()
        self.sync()
        self.changed()

    def discard(self):
        self.values = self.initial.copy()
        self.sync()
        self.preview()

    def preflight(self):
        if self.error or self.preview_error:
            raise ValueError(self.error or self.preview_error)
        if store.read() != self.initial:
            raise ValueError("La apariencia cambió en otra ventana. Reabrí EnvSettings.")

    def save(self):
        self.preflight()
        self.initial = store.write(self.values, self.initial)
