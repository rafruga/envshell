"""Private, temporary clipboard history using the existing Wayland clipboard."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import threading
from dataclasses import dataclass

MAX_ITEMS = 40
MAX_SIZE = 5_000_000

@dataclass(frozen=True)
class Clip:
    id: str
    preview: str
    image: bool

def parse_list(raw):
    entries = []
    for line in raw.decode("utf-8", "replace").split("\n"):
        key, sep, preview = line.partition("\t")
        if not sep or not key.isascii() or not key.isdigit() or len(key) > 20:
            continue
        preview = "".join(ch if ch.isprintable() else " " for ch in preview).strip()
        lower = preview.casefold()
        image = "binary data" in lower and ("image" in lower or any(
            ext in lower for ext in ("png", "jpeg", "jpg", "webp", "gif", "bmp", "tiff")))
        entries.append(Clip(key, preview[:160], image))
    return entries[:MAX_ITEMS]

def mime_from_bytes(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"): return "image/png"
    if data.startswith(b"\xff\xd8\xff"): return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")): return "image/gif"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP": return "image/webp"
    if len(data) >= 14 and data.startswith(b"BM") and data[6:10] == b"\x00"*4: return "image/bmp"
    if data.startswith((b"II*\x00", b"MM\x00*")): return "image/tiff"
    try:
        data.decode("utf-8", "strict")
        if b"\x00" not in data:
            return "text/plain;charset=utf-8"
    except UnicodeError:
        pass
    # Let wl-copy infer other image formats using xdg-mime.
    return None

class ClipboardHistory:
    def __init__(self):
        self._lock = threading.RLock()
        self._watchers = []
        self._closed = False
        self._temp = None
        self._cmd = None
        self.error = ""
        self._env = {k: v for k, v in os.environ.items() if not k.startswith("CLIPHIST_")}
        try:
            runtime = os.environ.get("XDG_RUNTIME_DIR")
            if not runtime or not Path(runtime).is_dir():
                raise RuntimeError("No hay directorio temporal de sesión")
            self._temp = tempfile.TemporaryDirectory(prefix="envshell-clipboard-", dir=runtime)
            path = Path(self._temp.name)
            (path/"config").write_text("", encoding="utf-8")
            self._db = path/"db"
            self._cmd = ["cliphist", "-config-path", str(path/"config"),
                         "-db-path", str(self._db), "-max-items", str(MAX_ITEMS),
                         "-max-dedupe-search", str(MAX_ITEMS),
                         "-preview-width", "140"]
            self.start()
        except (OSError, RuntimeError) as exc:
            self.error = str(exc)

    @property
    def running(self):
        return len(self._watchers) == 2 and all(p.poll() is None for p in self._watchers)

    def start(self):
        with self._lock:
            if self._closed or self._cmd is None:
                raise RuntimeError("El historial no está disponible")
            if self.running:
                return
            self.pause()
            if any(not shutil.which(c) for c in ("cliphist", "wl-paste", "wl-copy")):
                self.error = "Instalá cliphist y wl-clipboard"
                raise RuntimeError(self.error)
            try:
                # Separate watchers allow selecting the raw image even if text
                # is offered concurrently. cliphist respects CLIPBOARD_STATE.
                for kind in ("text", "image"):
                    self._watchers.append(subprocess.Popen(
                        ["wl-paste", "--type", kind, "--no-newline", "--watch", *self._cmd, "store"],
                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        env=self._env, start_new_session=True, umask=0o077))
            except OSError:
                self.pause()
                self.error = "No se pudo iniciar el historial"
                raise RuntimeError(self.error) from None
            self.error = ""

    def pause(self):
        with self._lock:
            watchers, self._watchers = self._watchers, []
            for p in watchers:
                try:
                    os.killpg(p.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            for p in watchers:
                try:
                    p.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(p.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    p.wait(timeout=1)

    def close(self):
        with self._lock:
            if self._closed: return
            self._closed = True
            try:
                self.pause()
            finally:
                if self._temp:
                    self._temp.cleanup()
                    self._temp = None

    def _call(self, command, data=None):
        if self._closed or not self._cmd:
            raise RuntimeError("El historial no está disponible")
        try:
            return subprocess.run([*self._cmd, command], input=data, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, check=True, timeout=3,
                                  env=self._env, umask=0o077).stdout
        except (OSError, subprocess.SubprocessError):
            raise RuntimeError("No se pudo acceder al historial") from None

    def list(self):
        with self._lock:
            if not self._cmd:
                raise RuntimeError(self.error or "Historial no disponible")
            if not self._db.exists():
                return []
            return parse_list(self._call("list"))

    @staticmethod
    def _id(key):
        if not isinstance(key, str) or not key.isascii() or not key.isdigit() or len(key)>20:
            raise ValueError("Elemento inválido")
        # Cliphist 0.7 expects the TSV prefix used by its list output.
        return (key+"\titem\n").encode("ascii")

    def restore(self, key):
        with self._lock:
            data = self._call("decode", self._id(key))
            if not data or len(data) > MAX_SIZE:
                raise RuntimeError("Elemento vacío o demasiado grande")
            mime = mime_from_bytes(data)
            args = ["wl-copy"] + (["--type", mime] if mime else [])
            try:
                subprocess.run(args, input=data, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               check=True, timeout=3)
            except (OSError, subprocess.SubprocessError):
                raise RuntimeError("No se pudo copiar el elemento") from None

    def delete(self, key):
        with self._lock:
            self._call("delete", self._id(key))
            return self.list()

    def clear(self):
        with self._lock:
            if self._cmd and self._db.exists():
                self._call("wipe")
            return self.list()
