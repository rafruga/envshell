
"""Media metadata and bounded, non-blocking Tidal artwork cache."""
from collections import OrderedDict
from dataclasses import dataclass, field
import time
from queue import Empty, Full, Queue
import subprocess
import threading
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener

import gi
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib

MAX_BYTES = 2 * 1024 * 1024
CACHE_SIZE = 32
COVER_SIZE = 96


@dataclass(frozen=True)
class Track:
    title: str
    artist: str
    art_url: str
    player: str
    status: str
    track_id: str = ""
    position: float | None = field(default=None, compare=False)
    duration: float | None = field(default=None, compare=False)
    sampled_at: float = field(default=0.0, compare=False)


def parse_microseconds(value):
    try:
        number = int(value)
        return number / 1_000_000 if number >= 0 else None
    except (ValueError, TypeError):
        return None


def read_track(preferred_player=None):
    base = "{{playerName}}\t{{status}}\t{{title}}\t{{artist}}\t{{mpris:artUrl}}"
    extended = base + "\t{{position}}\t{{mpris:length}}\t{{mpris:trackid}}"
    started = time.monotonic()
    try:
        result = subprocess.run(
            ["playerctl", "--all-players", "metadata", "--format", extended],
            capture_output=True, text=True, timeout=2,
        )
        if result.returncode != 0 or not result.stdout.strip():
            # No player: the shorter metadata format cannot produce anything
            # either. Retain it for players that reject extended metadata.
            detail = (result.stderr or "").casefold()
            if any(message in detail for message in ("no players found", "no player found", "no player could handle")):
                return None
            result = subprocess.run(
                ["playerctl", "--all-players", "metadata", "--format", base],
                capture_output=True, text=True, timeout=2,
            )
    except (OSError, subprocess.SubprocessError):
        return None

    candidates = []
    for line in result.stdout.splitlines():
        fields = line.split("\t", 7)
        if len(fields) >= 5 and fields[1] in ("Playing", "Paused"):
            candidates.append((fields + ["", "", ""])[:8])
    if not candidates:
        return None

    candidates.sort(key=lambda p: (
        bool(preferred_player) and p[0] != preferred_player,
        p[1] != "Playing",
        "sone" not in p[0].casefold(),
    ))
    player, status, title, artist, art_url, position, duration, track_id = candidates[0]
    return Track(title.strip() or "Media", artist.strip(), art_url.strip(),
                 player, status, track_id.strip(), parse_microseconds(position),
                 parse_microseconds(duration), started)


def track_key(track):
    if not track:
        return None
    return (track.player, track.track_id or (track.title, track.artist, track.art_url))


def estimate_position(track, now=None):
    if not track or track.position is None:
        return None
    pos = track.position
    if track.status == "Playing":
        elapsed = (time.monotonic() if now is None else now) - track.sampled_at
        pos += min(2.5, max(0.0, elapsed))
    return max(0.0, min(track.duration, pos)) if track.duration else max(0.0, pos)


def format_time(seconds):
    if seconds is None:
        return "--:--"
    total = max(0, int(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def send_seek(track, seconds):
    if not track or not track.duration or not 0 <= seconds <= track.duration:
        return False
    try:
        if track.track_id:
            result = subprocess.run(
                ["playerctl", "--player", track.player, "metadata", "mpris:trackid"],
                capture_output=True, text=True, timeout=2,
            )
            if result.returncode or result.stdout.strip() != track.track_id:
                return False
        result = subprocess.run(
            ["playerctl", "--player", track.player, "position", f"{seconds:.3f}"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2,
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def send_media_command(player, command):
    if not player or command not in ("previous", "play-pause", "next"):
        return
    try:
        subprocess.run(
            ["playerctl", "--player", player, command],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def load_tidal_cover(url):
    # Only the public HTTPS CDN used by Sone is enabled for now.
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname != "resources.tidal.com"
            or parsed.port not in (None, 443)
            or parsed.username is not None or parsed.password is not None):
        return None

    opener = build_opener(NoRedirect())
    req = Request(url, headers={"User-Agent": "envShell-media/2", "Accept": "image/jpeg"})
    with opener.open(req, timeout=4) as response:
        if response.headers.get_content_type() != "image/jpeg":
            return None
        data = response.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        return None

    loader = GdkPixbuf.PixbufLoader.new_with_type("jpeg")
    loader.connect("size-prepared", lambda l, w, h: l.set_size(COVER_SIZE, COVER_SIZE))
    try:
        loader.write(data)
    finally:
        loader.close()
    return loader.get_pixbuf()


class ArtworkLoader:
    """One worker; only the latest queued request; memory-only LRU cache."""
    def __init__(self, callback):
        self.callback = callback
        self.pending = Queue(maxsize=1)
        threading.Thread(target=self._run, daemon=True).start()

    def request(self, url):
        try:
            self.pending.get_nowait()
        except Empty:
            pass
        try:
            self.pending.put_nowait(url)
        except Full:
            pass

    def _run(self):
        cache = OrderedDict()
        while True:
            url = self.pending.get()
            if url in cache:
                pixbuf = cache[url]
                cache.move_to_end(url)
            else:
                try:
                    pixbuf = load_tidal_cover(url)
                except Exception:
                    # Missing artwork is harmless; don't retry each poll.
                    pixbuf = None
                cache[url] = pixbuf
                if len(cache) > CACHE_SIZE:
                    cache.popitem(last=False)
            GLib.idle_add(self.callback, url, pixbuf)
