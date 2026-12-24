"""Control-center device selection and real DDC/CI monitor brightness."""
from dataclasses import dataclass
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import threading
import time

from gi.repository import Gtk, GLib, Pango
from loguru import logger
from utils.notch_osd import notch_osd


class DeviceError(RuntimeError):
    pass


class DisplayChanged(DeviceError):
    pass


def command(program, *args, timeout=4):
    """Read/write only explicitly requested settings; never run as root."""
    if not shutil.which(program):
        raise DeviceError(f"Falta {program}")
    try:
        proc = subprocess.run([program, *args], capture_output=True, text=True,
                              timeout=timeout, env={**os.environ, "LC_ALL": "C"},
                              check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise DeviceError(f"{program}: {exc}") from exc
    if proc.returncode:
        details = (proc.stderr or proc.stdout).strip().splitlines()
        raise DeviceError(f"{program}: {details[-1][:240] if details else 'operación no disponible'}")
    return proc.stdout.strip()


@dataclass(frozen=True)
class Device:
    kind: str
    name: str
    title: str
    selected: bool


def read_audio():
    result = []
    for kind in ("sink", "source"):
        try:
            default = command("pactl", "get-default-" + kind)
        except DeviceError:
            # A missing default does not prevent listing available devices.
            default = ""
        entries = json.loads(command("pactl", "--format=json", "list", kind + "s"))
        if not isinstance(entries, list):
            raise DeviceError("Respuesta de audio inesperada")
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            name = entry.get("name", "")
            props = entry.get("properties") or {}
            if not isinstance(name, str) or not name or name.startswith(("-", "@")):
                continue
            if kind == "source" and (name.endswith(".monitor") or
                                     props.get("device.class") == "monitor"):
                continue
            title = str(entry.get("description") or props.get("device.description") or name)
            result.append(Device(kind, name, title, name == default))
    return tuple(sorted(result, key=lambda item: (item.kind, not item.selected, item.title.casefold())))


def select_audio(device):
    if device.kind not in ("sink", "source") or not device.name or device.name.startswith(("-", "@")):
        raise DeviceError("Dispositivo no válido")
    command("pactl", "set-default-" + device.kind, device.name)
    if command("pactl", "get-default-" + device.kind) != device.name:
        raise DeviceError("El servidor no confirmó el cambio de dispositivo")
    # Do not force per-application routes or change the mute state.


def style(widget, *names):
    ctx = widget.get_style_context()
    for name in names:
        ctx.add_class(name)
    return widget


def label(text, name, limit=None):
    lab = style(Gtk.Label(label=text, xalign=0), name)
    if limit:
        lab.set_ellipsize(Pango.EllipsizeMode.END)
        lab.set_max_width_chars(limit)
        lab.set_single_line_mode(True)
    return lab


def image(name, size=18):
    icon = Gtk.Image.new_from_icon_name(name, Gtk.IconSize.BUTTON)
    icon.set_pixel_size(size)
    return icon


class AudioDevicesView(Gtk.Box):
    """A live device selector; reads only while open, serializes changes."""
    def __init__(self, changed):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._changed = changed
        self._active = False
        self._disposed = False
        self._busy = False
        self._timer = 0
        self._snapshot = None
        self._rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._status = label("Consultando dispositivos…", "cc-muted")
        self._status.set_line_wrap(True)
        self.pack_start(label("Dispositivos de audio", "cc-calendar-heading"), False, False, 0)
        self.pack_start(self._status, False, False, 0)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_propagate_natural_height(True)
        scroll.set_max_content_height(340)
        scroll.add(self._rows)
        self.pack_start(scroll, True, True, 0)
        self.connect("destroy", self._destroy)

    def _destroy(self, *_):
        self._disposed = True
        self.stop()

    def start(self):
        if self._active or self._disposed:
            return
        self._active = True
        self._refresh()
        self._timer = GLib.timeout_add_seconds(3, self._refresh)

    def stop(self):
        self._active = False
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _refresh(self):
        if self._active and not self._busy:
            self._busy = True
            threading.Thread(target=self._worker, args=(None,), daemon=True).start()
        return self._active

    def _choose(self, _, device):
        if not self._active or self._busy or device.selected or device not in (self._snapshot or ()):
            return
        self._busy = True
        self._status.set_text("Cambiando dispositivo…")
        self._rows.set_sensitive(False)
        threading.Thread(target=self._worker, args=(device,), daemon=True).start()

    def _worker(self, device):
        selected = False
        error = None
        if device:
            try:
                select_audio(device)
                selected = True
            except Exception as exc:
                error = str(exc)
        try:
            entries = read_audio()
        except Exception as exc:
            entries = None
            error = error or str(exc)
        GLib.idle_add(self._apply, entries, error, selected)

    def _apply(self, entries, error, selected):
        self._busy = False
        if self._disposed:
            return False
        if selected:
            self._changed()
        if not self._active:
            self._snapshot = None
            return False
        self._rows.set_sensitive(True)
        if error:
            logger.warning(f"[Audio devices] {error}")
            self._status.set_text("No se pudo confirmar el cambio de dispositivo." if entries is not None else
                                  "Dispositivos no disponibles. Revisá pactl / PipeWire.")
            self._status.set_tooltip_text(error)
        else:
            self._status.set_text("Elegí la entrada y salida predeterminadas.")
            self._status.set_tooltip_text(None)
        if entries == self._snapshot and entries is not None:
            return False
        self._snapshot = entries
        for child in self._rows.get_children():
            self._rows.remove(child)
        if entries is None:
            return False
        for kind, heading, glyph in (("sink", "Salida", "audio-headphones-symbolic"),
                                     ("source", "Entrada", "audio-input-microphone-symbolic")):
            group = style(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3), "cc-group")
            group.pack_start(label(heading, "cc-device-section"), False, False, 0)
            found = [entry for entry in entries if entry.kind == kind]
            for entry in found:
                button = style(Gtk.Button(), "cc-device-row")
                if entry.selected:
                    style(button, "cc-device-selected")
                row = Gtk.Box(spacing=9)
                row.pack_start(image(glyph), False, False, 0)
                row.pack_start(label(entry.title, "cc-title", 28), True, True, 0)
                if entry.selected:
                    row.pack_end(style(image("object-select-symbolic"), "cc-device-check"), False, False, 0)
                button.add(row)
                button.set_tooltip_text(entry.title + (" · Predeterminado" if entry.selected else ""))
                button.connect("clicked", self._choose, entry)
                group.pack_start(button, False, False, 0)
            if not found:
                group.pack_start(label("Sin dispositivos disponibles", "cc-muted"), False, False, 0)
            self._rows.pack_start(group, False, False, 0)
        self._rows.show_all()
        return False


@dataclass(frozen=True)
class DisplayTarget:
    connector: str
    edid: str


def active_display(sysfs=Path("/sys/class/drm")):
    """Select the focused active connector via its actual EDID, never by guesswork."""
    monitors = json.loads(command("hyprctl", "-j", "monitors"))
    active = [m for m in monitors if not m.get("disabled", False)]
    if not active:
        raise DeviceError("No hay pantalla activa")
    monitor = next((m for m in active if m.get("focused")), active[0])
    connector = str(monitor.get("name", ""))
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,45}", connector):
        raise DeviceError("Conector de pantalla no reconocido")
    candidates = set()
    for path in sysfs.glob("card*-" + connector):
        try:
            if (path / "status").read_text().strip() != "connected":
                continue
            data = (path / "edid").read_bytes()[:128]
            if (len(data) == 128 and data[:8] == bytes.fromhex("00ffffffffffff00")
                    and sum(data) % 256 == 0):
                candidates.add(data.hex())
        except OSError:
            continue
    if len(candidates) != 1:
        raise DeviceError("No se pudo identificar la pantalla por EDID")
    return DisplayTarget(connector, candidates.pop())


def parse_brightness(text):
    match = re.search(r"^VCP\s+10\s+C\s+(\d+)\s+(\d+)\s*$", text, re.M | re.I)
    if not match:
        raise DeviceError("La pantalla no ofrece brillo DDC/CI (VCP 10)")
    current, maximum = map(int, match.groups())
    if not 0 <= current <= maximum <= 65535 or maximum == 0:
        raise DeviceError("Rango de brillo no válido")
    return current, maximum


def get_brightness(target, timeout=15):
    return parse_brightness(command("ddcutil", "--edid", target.edid,
                                    "--terse", "getvcp", "10", timeout=timeout))


@dataclass(frozen=True)
class BrightnessResult:
    requested: int
    values: tuple | None
    confirmed: bool
    detail: str = ""


def set_brightness(target, percent, maximum):
    if not 0 <= percent <= 100 or not 0 < maximum <= 65535:
        raise DeviceError("Valor de brillo fuera de rango")
    try:
        current_target = active_display()
    except Exception as exc:
        raise DisplayChanged("No se pudo confirmar la pantalla activa") from exc
    if current_target != target:
        raise DisplayChanged("La pantalla cambió; volvé a abrir los controles")
    raw = round(percent * maximum / 100)
    # Some monitors acknowledge a write well before their VCP value settles.
    # Send exactly one brightness write, then explicitly read back after a delay.
    # Never disable the slider solely on an internal verification mismatch.
    write_error = ""
    try:
        command("ddcutil", "--edid", target.edid, "--noverify",
                "setvcp", "10", str(raw), timeout=15)
    except DeviceError as exc:
        write_error = str(exc)
    values = None
    last_error = ""
    for delay in (0.45, 0.85, 1.25):
        time.sleep(delay)
        try:
            values = get_brightness(target, timeout=5)
        except DeviceError as exc:
            last_error = str(exc)
            continue
        value, reported_max = values
        # A one-step difference is common when monitor firmware rounds values.
        expected = round(percent * reported_max / 100)
        if abs(value - expected) <= 1:
            return BrightnessResult(percent, values, True, write_error)
    if values is not None:
        actual = round(values[0] * 100 / values[1])
        detail = f"Solicitado {percent}%; monitor informa {actual}%."
        if write_error:
            detail += " " + write_error
        return BrightnessResult(percent, values, False, detail)
    return BrightnessResult(percent, None, False,
                            write_error or last_error or "No se pudo leer el valor posterior")


class BrightnessControl(Gtk.Box):
    """Real hardware brightness; coalesces gestures and serializes DDC requests."""
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._target = None
        self._maximum = 0
        self._relative_pending = 0
        self._probing = False
        self._syncing = False
        self._busy = False
        self._pending = None
        self._timer = 0
        self._disposed = False
        header = Gtk.Box(spacing=8)
        header.pack_start(label("Brillo", "cc-title"), True, True, 0)
        self.value = label("—", "cc-value")
        header.pack_end(self.value, False, False, 0)
        self.pack_start(header, False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(image("display-brightness-symbolic", 19), False, False, 0)
        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.scale.set_draw_value(False)
        self.scale.set_hexpand(True)
        self.scale.set_sensitive(False)
        self.scale.connect("value-changed", self._on_value)
        row.pack_start(self.scale, True, True, 0)
        self.pack_start(row, False, False, 0)
        self.status = label("Consultando monitor…", "cc-muted")
        self.status.set_line_wrap(True)
        self.status.set_no_show_all(True)
        self.status.show()
        self.pack_start(self.status, False, False, 0)
        self.connect("destroy", self._destroy)

    def _destroy(self, *_):
        self._disposed = True
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        self._pending = None
        self._relative_pending = 0

    def adjust_relative(self, delta):
        """Queue an actual relative adjustment using the existing serialized DDC path."""
        if self._disposed or delta not in (-5, 5):
            return False
        if self._probing or self._target is None or self._maximum <= 0:
            self._relative_pending = max(-100, min(100, self._relative_pending + delta))
            if not self._busy:
                self.refresh()
            return True
        current = round(self.scale.get_value())
        desired = max(0, min(100, current + delta))
        if current != desired:
            # This takes the same value-changed -> debounce -> write path
            # as dragging the control-center slider.
            self.scale.set_value(desired)
        return True

    def refresh(self):
        if self._disposed or self._busy or self._pending is not None:
            return
        self._busy = True
        self._probing = True
        self.scale.set_sensitive(False)
        self.status.set_text("Consultando monitor…")
        self.status.show()
        threading.Thread(target=self._probe, daemon=True).start()

    def _probe(self):
        target, values, error = None, None, None
        try:
            if not shutil.which("ddcutil"):
                raise DeviceError("Instalá ddcutil para controlar el brillo")
            target = active_display()
            values = get_brightness(target)
        except Exception as exc:
            error = str(exc)
        GLib.idle_add(self._finish_probe, target, values, error)

    def _finish_probe(self, target, values, error):
        self._busy = False
        self._probing = False
        delta, self._relative_pending = self._relative_pending, 0
        if self._disposed:
            return False
        if error:
            if target is not None and target == self._target and self._maximum > 0:
                # A previously validated display is still attached. A temporary
                # failed read is not proof it lost hardware brightness support.
                self.value.set_text("—")
                self.scale.set_sensitive(True)
                self._notice("Lectura no confirmada; podés reintentar.", error)
            else:
                self._show_error(error)
        else:
            self._target = target
            self._maximum = values[1]
            self._show_value(*values)
            if delta:
                current = round(self.scale.get_value())
                desired = max(0, min(100, current + delta))
                if current != desired:
                    self.scale.set_value(desired)
        return False

    def _show_error(self, error):
        self._relative_pending = 0
        self._target = None
        self._maximum = 0
        self._pending = None
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        self.scale.set_sensitive(False)
        self.value.set_text("—")
        self.status.set_text("DDC/CI no disponible" if not error.startswith("Instalá") else error)
        self.status.set_tooltip_text(error)
        self.status.show()
        logger.warning(f"[Display brightness] {error}")

    def _notice(self, message, detail):
        self.status.set_text(message)
        self.status.set_tooltip_text(detail)
        self.status.show()
        logger.warning(f"[Display brightness] {detail}")

    def _show_value(self, current, maximum):
        self._maximum = maximum
        self._syncing = True
        try:
            percent = round(current * 100 / maximum)
            self.scale.set_value(percent)
            self.value.set_text(f"{percent}%")
        finally:
            self._syncing = False
        self.status.hide()
        self.scale.set_sensitive(True)

    def _on_value(self, scale, *_):
        if self._syncing or not self._target or self._disposed:
            return
        self._pending = round(scale.get_value())
        self.value.set_text(f"{self._pending}%…")
        self.status.hide()
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add(450, self._flush)

    def _flush(self):
        self._timer = 0
        if self._disposed or self._busy or self._pending is None or not self._target:
            return False
        percent, self._pending = self._pending, None
        self._busy = True
        threading.Thread(target=self._write, args=(self._target, percent, self._maximum), daemon=True).start()
        return False

    def _write(self, target, percent, maximum):
        result, error, changed = None, None, False
        try:
            result = set_brightness(target, percent, maximum)
        except DisplayChanged as exc:
            error, changed = str(exc), True
        except Exception as exc:
            error = str(exc)
        GLib.idle_add(self._finish_write, result, error, changed)

    def _finish_write(self, result, error, changed=False):
        self._busy = False
        if self._disposed:
            return False
        if changed:
            self._show_error(error)
            return False
        if result and result.values:
            self._maximum = result.values[1]
        # A newer gesture wins, regardless of whether the earlier readback failed.
        if self._pending is not None:
            if not self._timer:
                self._timer = GLib.timeout_add(450, self._flush)
            return False
        if error:
            self.value.set_text("—")
            self.scale.set_sensitive(True)
            self._notice("No se pudo confirmar el ajuste.", error)
        elif result.confirmed:
            self._show_value(*result.values)
            current, maximum = result.values
            notch_osd.publish("brightness", round(current * 100 / maximum))
        elif result.values is not None:
            self._show_value(*result.values)
            current, maximum = result.values
            actual = round(current * 100 / maximum)
            self.value.set_text(f"{actual}%?")
            self._notice(f"Solicitado {result.requested}% · leído {actual}% (sin confirmar).",
                         result.detail)
        else:
            self.value.set_text(f"{result.requested}%?")
            self.scale.set_sensitive(True)
            self._notice("Brillo solicitado; sin confirmar.", result.detail)
        return False
