"""Opt-in wallpaper scheduling, with bounded scanning and shared wallpaper service."""
from datetime import datetime
from itertools import islice
from pathlib import Path
import threading
from gi.repository import GLib
from loguru import logger
from modules.envlight.picker_data import valid_wallpaper
from utils import personalization_store as store

def candidates(folder):
    if not folder: return []
    root = Path(folder)
    if not root.is_dir(): return []
    return sorted((p for p in islice(root.iterdir(), 4096) if valid_wallpaper(p)),
                  key=lambda p: (p.name.casefold(), p.name))

def select(values, now):
    if values["mode"] == "off": return None, None
    if values["mode"] == "daynight":
        phase = "day" if values["dawn"] <= now.hour < values["dusk"] else "night"
        key = (phase, values[phase], values["dawn"], values["dusk"])
        path = Path(values[phase]) if values[phase] else None
        return key, path if path and valid_wallpaper(path) else None
    slot = int(now.timestamp()) // (values["interval"]*60)
    key = ("rotate", values["folder"], values["interval"], slot)
    files = candidates(values["folder"])
    return key, files[slot % len(files)] if files else None

class WallpaperSchedule:
    def __init__(self, service):
        self.service = service
        self.timer = 0
        self.last = None
        self.busy = False
        self.stopped = True
        self.error = None

    def start(self):
        if self.timer: return
        self.stopped = False
        self.timer = GLib.timeout_add_seconds(30, self.tick)
        self.tick()

    def stop(self):
        self.stopped = True
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def tick(self):
        if self.stopped: return False
        if self.busy: return True
        try:
            values = store.read()
            if values["mode"] == "off":
                self.last = None; self.error = None
                return True
        except (OSError, ValueError) as exc:
            self.report(exc); return True
        now = datetime.now()
        # Do not scan the library while the same time slot is active.
        if values["mode"] == "rotate":
            key = ("rotate", values["folder"], values["interval"], int(now.timestamp())//(values["interval"]*60))
            if key == self.last: return True
        else:
            phase = "day" if values["dawn"] <= now.hour < values["dusk"] else "night"
            if (phase, values[phase], values["dawn"], values["dusk"]) == self.last: return True
        self.busy = True
        def worker():
            key = None
            error = None
            try:
                key, target = select(values, now)
                if key != self.last and not self.stopped and store.read() == values:
                    if target is None: raise ValueError("No hay una imagen válida para el horario.")
                    target = target.resolve()
                    # Shared lock serializes manual selections and scheduling.
                    with self.service._lock:
                        if not self.stopped and store.read() == values and self.service.current() != target:
                            self.service.apply(target)
                else:
                    key = self.last
            except (OSError, ValueError, RuntimeError) as exc:
                error = str(exc); key = None
            finally:
                GLib.idle_add(self.finish, key, error)
        threading.Thread(target=worker, daemon=True).start()
        return True

    def report(self, error):
        message = str(error)
        if self.error != message:
            logger.warning("[Wallpaper schedule] {}", message)
            self.error = message

    def finish(self, key, error):
        self.busy = False
        if error: self.report(error)
        else:
            self.last = key
            self.error = None
        return False
