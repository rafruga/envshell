"""Frame pacing shared by the active Dock implementations."""
import os


class FrameGate:
    """Skip expensive updates on fast displays, while keeping elapsed-time easing."""
    def __init__(self, fps=None):
        if fps is None:
            value = os.environ.get("ENVSHELL_GRAPHICS_FPS", "120").casefold()
            if value == "native":
                fps = 0
            else:
                try:
                    fps = int(value)
                except ValueError:
                    fps = 120
                if fps not in (60, 90, 120, 144, 165, 240):
                    fps = 120
        self.period = 1_000_000 / fps if fps else 0
        self.due = None

    def reset(self):
        self.due = None

    def allow(self, now):
        if not self.period:
            return True
        if self.due is None or now < self.due - 4 * self.period:
            self.due = now + self.period
            return True
        # A small tolerance handles refresh timestamp jitter without reducing
        # 240 Hz to 80 Hz through integer rounding.
        if now + 500 < self.due:
            return False
        self.due += self.period * (1 + max(0, int((now + 500 - self.due) // self.period)))
        return True
