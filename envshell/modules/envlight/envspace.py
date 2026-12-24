"""Small, non-rendering bridge from EnvLight to the compositor's Hymission plugin."""
from concurrent.futures import ThreadPoolExecutor
import subprocess
from loguru import logger

_SETTINGS = '{\n    plugin = {\n        hymission = {\n            layout_engine = "natural",\n            workspace_strip_anchor = "top",\n            selected_expand_scale = 1.0,\n            hover_expand_scale = 1.0,\n            overview_focus_follows_mouse = 0,\n            show_focus_indicator = 1,\n            focus_selected_color = "rgba(ffffffdc)",\n            toggle_switch_mode = 1,\n            switch_toggle_auto_next = 1,\n            switch_release_key = "Super_L",\n        },\n    },\n}'
_ACTIONS = {
    "open": 'local f=hl.plugin.hymission.open; hl.config(' + _SETTINGS + '); f("onlycurrentworkspace")',
    "next": 'local f=hl.plugin.hymission.toggle; hl.config(' + _SETTINGS + '); f("forceall")',
    "previous": 'local f=hl.plugin.hymission.toggle; hl.config(' + _SETTINGS + '); f("forceall,reverse")',
    "close": 'hl.plugin.hymission.close()',
}


class EnvSpace:
    """Native plugin handles preview rendering, selection, and modifier release."""
    def __init__(self):
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="envspace")
        self._destroyed = False

    def _request(self, action):
        if not self._destroyed:
            self._pool.submit(self._run, action)

    @staticmethod
    def _run(action):
        try:
            result = subprocess.run(
                ["hyprctl", "eval", _ACTIONS[action]],
                capture_output=True, text=True, timeout=3, check=False,
            )
            output = result.stdout.strip()
            if result.returncode or output.lower() != "ok":
                raise RuntimeError((result.stderr.strip() or output or "sin respuesta")[:250])
        except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
            # Close is best-effort, e.g. when a plugin is temporarily unloaded.
            if action != "close":
                logger.warning("[EnvSpace] {}", exc)
                try:
                    subprocess.run(["notify-send", "EnvSpace", "Hymission no está disponible. Revisá hyprpm reload."],
                                   timeout=2, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except (OSError, subprocess.SubprocessError):
                    pass

    def toggle_manual(self):
        self._request("open")

    def cycle(self, delta):
        self._request("previous" if delta < 0 else "next")

    def confirm(self, hold_only=False):
        # Kept for old IPC clients: Hymission commits itself on Super release.
        return None

    def cancel(self):
        self._request("close")

    def destroy(self):
        if not self._destroyed:
            self.cancel()
            self._destroyed = True
            self._pool.shutdown(wait=False, cancel_futures=False)
