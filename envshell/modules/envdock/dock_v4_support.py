"""Dock v4: small dependency-free geometry, order and animation helpers."""
import json
import math
import os
import tempfile
from pathlib import Path


def key(value):
    return str(value).casefold()


def ordered(items, preferred):
    """Keep known items in preferred order; append newcomers in current order."""
    rank = {key(v): i for i, v in enumerate(preferred)}
    return sorted(items, key=lambda v: rank.get(key(v), len(rank)))


def move_relative(items, source, target, after=False):
    result = list(items)
    index = {key(v): v for v in result}
    source, target = index.get(key(source)), index.get(key(target))
    if source is None or target is None or source == target:
        return result
    result.remove(source)
    result.insert(result.index(target) + bool(after), source)
    return result


class DockOrder:
    """Separate user order from the native configuration and favorite overrides."""
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else Path.home() / ".config/envshell/dock-order.json"

    def load(self):
        if self.path.is_symlink():
            raise ValueError("El orden del dock es un enlace simbólico")
        if not self.path.exists():
            return []
        data = json.loads(self.path.read_text(encoding="utf-8"))
        pins = data.get("pinned") if isinstance(data, dict) else None
        if not isinstance(pins, list) or any(not isinstance(x, str) or not x for x in pins):
            raise ValueError("Orden de favoritos inválido")
        return pins

    def save(self, pins):
        self.load()  # Never overwrite a malformed or linked file.
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=".dock-order-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump({"pinned": list(pins)}, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)


def monitor_box(monitor):
    scale = float(monitor.get("scale", 1)) or 1
    w, h = float(monitor["width"]), float(monitor["height"])
    if int(monitor.get("transform", 0)) % 2:
        w, h = h, w
    return float(monitor["x"]), float(monitor["y"]), w / scale, h / scale


def select_monitor(monitors, geometry=None):
    candidates = [m for m in monitors if not m.get("disabled", False)]
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    if geometry:
        try:
            return min(candidates, key=lambda m: sum(
                abs(a - b) for a, b in zip(monitor_box(m), geometry)))
        except (KeyError, TypeError, ValueError):
            pass
    return next((m for m in candidates if m.get("focused")), candidates[0])


def dock_rect(monitor, width, height, gap, position, full=False):
    x, y, w, h = monitor_box(monitor)
    width = min(w, max(1, width))
    height = min(h, max(1, height))
    gap = 0 if full else max(0, gap)
    if position == "bottom":
        width = w if full else width
        return x + (w - width) / 2, y + h - gap - height, width, height
    height = h if full else height
    return (x + gap if position == "left" else x + w - gap - width,
            y + (h - height) / 2, width, height)


def overlaps(a, b):
    x, y, w, h = a
    X, Y, W, H = b
    return min(x+w, X+W) > max(x, X) and min(y+h, Y+H) > max(y, Y)


def visibility_geometry(monitor, clients, rect):
    active = monitor.get("activeWorkspace", {}).get("id")
    special = monitor.get("specialWorkspace", {}).get("id", 0)
    ids = {active}
    if special:
        ids.add(special)
    current = [w for w in clients if w.get("mapped", True)
               and not w.get("hidden", False)
               and w.get("workspace", {}).get("id") in ids
               and w.get("monitor", monitor.get("id")) == monitor.get("id")]
    fullscreen = any(str(w.get("fullscreen", 0)) in ("1", "2", "3", "True") for w in current)
    collision = False
    for window in current:
        try:
            collision |= overlaps(rect, tuple(map(float, (*window["at"], *window["size"]))))
        except (KeyError, ValueError, TypeError):
            continue
    return bool(current), fullscreen, collision


def motion_values(now, appeared, launched):
    """Finite, time-based animation; no timers or drawing dependencies."""
    a = min(1.0, max(0.0, (now - appeared) / .18)) if appeared is not None else 1.0
    t = min(1.0, max(0.0, (now - launched) / .35)) if launched is not None else 1.0
    wave = math.sin(math.pi * t) if t < 1.0 else 0.0
    return 1 - (1-a)**3, 7 * wave, 1 - .08 * wave, a < 1 or t < 1
