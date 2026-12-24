"""Capture screenshots on demand, without a second notification service."""
from datetime import datetime
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time

GEOMETRY = re.compile(r"-?\d+,-?\d+ [1-9]\d*x[1-9]\d*\Z")

def picture_folder():
    base = Path.home()/"Pictures"
    if shutil.which("xdg-user-dir"):
        try:
            value = subprocess.check_output(["xdg-user-dir", "PICTURES"], timeout=2,
                                            stderr=subprocess.DEVNULL, text=True).strip()
            if value and Path(value).is_absolute() and Path(value) != Path.home():
                base = Path(value)
        except (OSError, subprocess.SubprocessError):
            pass
    return base/"Screenshots"

def notify(summary, body):
    if not shutil.which("notify-send"):
        return
    # Do not rely on notification actions or wait for a reply.
    try:
        subprocess.run(["notify-send", "-a", "EnvShell", "-i", "camera-photo-symbolic",
                        "-u", "normal", "-t", "4000", summary, body],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=False, timeout=2)
    except (OSError, subprocess.SubprocessError):
        pass

class ScreenshotService:
    def __init__(self):
        self._lock = threading.Lock()
        self._busy = False
        self._stopped = False
        self._process = None

    def start(self, region):
        if any(not shutil.which(cmd) for cmd in (("grim", "slurp", "wl-copy") if region else ("grim","wl-copy"))):
            raise RuntimeError("Instalá grim, slurp y wl-clipboard")
        with self._lock:
            if self._busy or self._stopped:
                return False
            self._busy = True
        threading.Thread(target=self._capture, args=(region,), daemon=True).start()
        return True

    def stop(self):
        with self._lock:
            self._stopped = True
            if self._process and self._process.poll() is None:
                try:
                    self._process.terminate()
                except ProcessLookupError:
                    pass

    def _run(self, args, *, timeout, stdin=None, capture=False):
        with self._lock:
            if self._stopped:
                raise RuntimeError("Captura cancelada")
            p = subprocess.Popen(args, stdin=stdin or subprocess.DEVNULL,
                                 stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
            self._process = p
        try:
            output, _ = p.communicate(timeout=timeout)
            return p.returncode, output
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            raise RuntimeError("Tiempo de espera agotado") from None
        finally:
            with self._lock:
                self._process = None

    def _capture(self, region):
        tmp = None
        try:
            # Allow the already-open EnvShell surfaces to disappear from
            # the compositor before capturing.
            time.sleep(0.18)
            options = []
            if region:
                status, output = self._run(
                    ["slurp", "-d", "-b", "#00000055", "-c", "#ffffffe0", "-s", "#ffffff08", "-w", "2"],
                    timeout=120, capture=True)
                if status != 0 or not output:
                    return
                geometry = output.decode("ascii", "strict").strip()
                if not GEOMETRY.fullmatch(geometry):
                    raise RuntimeError("Región inválida")
                options = ["-g", geometry]
                time.sleep(0.12)
            folder = picture_folder()
            folder.mkdir(parents=True, exist_ok=True)
            fd, raw = tempfile.mkstemp(prefix=".envshell-capture-", suffix=".png", dir=folder)
            os.close(fd)
            tmp = Path(raw)
            status, _ = self._run(["grim", "-t", "png", *options, str(tmp)], timeout=15)
            if status != 0 or tmp.stat().st_size < 8:
                raise RuntimeError("No se pudo capturar la pantalla")
            with tmp.open("rb") as data:
                if data.read(8) != b"\x89PNG\r\n\x1a\n":
                    raise RuntimeError("Captura inválida")
            name = datetime.now().strftime("Captura-%Y-%m-%d-%H%M%S-%f.png")
            destination = folder/name
            os.replace(tmp, destination)
            tmp = None
            copied = False
            try:
                with destination.open("rb") as image:
                    status, _ = self._run(["wl-copy", "--type", "image/png"], timeout=5, stdin=image)
                copied = status == 0
            except (OSError, RuntimeError):
                pass
            if not self._stopped:
                notify("Captura guardada", name + (" · Copiada al portapapeles" if copied else " · No se pudo copiar"))
        except (OSError, RuntimeError, UnicodeError):
            if not self._stopped:
                notify("No se pudo capturar la pantalla", "Comprobá grim y slurp, o intentá de nuevo.")
        finally:
            try:
                if tmp is not None:
                    tmp.unlink(missing_ok=True)
            finally:
                with self._lock:
                    self._busy = False
