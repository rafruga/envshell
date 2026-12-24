"""Read CAVA's default output monitor without recording or saving audio."""
import atexit
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time

BARS = 8
ZERO = (0.0,) * BARS
CONFIG = """[general]
bars = 8
framerate = 30
autosens = 1

[input]
method = pulse
source = auto

[output]
method = raw
raw_target = /dev/stdout
data_format = ascii
ascii_max_range = 100
bar_delimiter = 59
frame_delimiter = 10
channels = mono
"""


def parse_frame(line):
    try:
        values = [int(value) for value in line.strip().rstrip(";").split(";")]
    except ValueError:
        return None
    if len(values) != BARS:
        return None
    return tuple(max(0, min(100, value)) / 100 for value in values)


class AudioMeter:
    def __init__(self):
        self._lock = threading.Lock()
        self._generation = 0
        self._active = False
        self._proc = None
        self._levels = ZERO
        self._updated = 0.0
        self._binary = shutil.which("cava")
        if not self._binary:
            print("[Notch] CAVA no instalado; visualizador en reposo.")
        atexit.register(self.close)

    def set_active(self, active):
        active = bool(active)
        with self._lock:
            if self._active == active:
                return
            self._active = active
            self._generation += 1
            generation = self._generation
            proc = self._proc
            self._proc = None
            self._levels = ZERO
            self._updated = 0.0
        if proc is not None:
            try:
                proc.terminate()
            except OSError:
                pass
        if active and self._binary:
            threading.Thread(target=self._read, args=(generation,), daemon=True).start()

    def close(self):
        self.set_active(False)

    def sample(self):
        with self._lock:
            if time.monotonic() - self._updated > 0.6:
                return ZERO
            return self._levels

    def _read(self, generation):
        proc = None
        try:
            with tempfile.TemporaryDirectory(prefix="envshell-cava-") as folder:
                config = Path(folder) / "config"
                config.write_text(CONFIG, encoding="utf-8")
                proc = subprocess.Popen(
                    [self._binary, "-p", str(config)],
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    text=True, bufsize=1,
                )
                try:
                    with self._lock:
                        if generation != self._generation or not self._active:
                            return
                        self._proc = proc
                    for line in proc.stdout:
                        values = parse_frame(line)
                        if values is None:
                            continue
                        with self._lock:
                            if generation != self._generation or not self._active:
                                break
                            self._levels = values
                            self._updated = time.monotonic()
                finally:
                    if proc.poll() is None:
                        proc.terminate()
                    try:
                        proc.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                    if proc.stdout is not None:
                        proc.stdout.close()
                with self._lock:
                    if self._generation == generation:
                        self._proc = None
                        self._levels = ZERO
                        if self._active and proc.returncode not in (0, None):
                            print("[Notch] CAVA se cerro (codigo %s)." % proc.returncode)
        except OSError as exc:
            print("[Notch] Error de CAVA:", exc)
