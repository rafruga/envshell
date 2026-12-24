"""Small, bounded image caches and cancellable asynchronous thumbnail work."""
from collections import deque
import threading

MIB = 1024 * 1024


def pixel_bytes(image):
    if hasattr(image, "get_stride"):
        return image.get_stride() * image.get_height()
    return image.get_rowstride() * image.get_height()


def trim_images(cache, max_items, max_bytes, protected=()):
    """Evict LRU images, never a currently visible card."""
    protected = set(protected)
    total = sum(pixel_bytes(image) for image in cache.values())
    for key in list(cache):
        if len(cache) <= max_items and total <= max_bytes:
            break
        if key not in protected:
            total -= pixel_bytes(cache.pop(key))
    return total


class LatestImages:
    """Only one decoding job or undelivered result at any time.
    Workers never own Gtk widgets; the main thread owns the result targets.
    """
    def __init__(self, decode, deliver, schedule):
        self.decode = decode
        self.deliver = deliver
        self.schedule = schedule
        self.condition = threading.Condition()
        self.pending = deque()
        self.generation = 0
        self.running = False
        self.closed = False
        self.waiting = None

    def update(self, generation, keys=()):
        with self.condition:
            if self.closed:
                return
            self.generation = generation
            self.pending = deque((generation, key) for key in dict.fromkeys(keys))
            if self.pending and not self.running:
                self.running = True
                threading.Thread(target=self._run, daemon=True).start()

    def close(self):
        with self.condition:
            self.closed = True
            self.pending.clear()
            self.condition.notify_all()

    def _run(self):
        while True:
            with self.condition:
                if self.closed or not self.pending:
                    self.running = False
                    return
                item = self.pending.popleft()
            try:
                image = self.decode(item[1])
            except Exception:
                image = None
            with self.condition:
                if self.closed or item[0] != self.generation:
                    continue
                self.waiting = item
            try:
                self.schedule(self._deliver, item, image)
            except Exception:
                with self.condition:
                    self.waiting = None
            with self.condition:
                self.condition.wait_for(lambda: self.closed or self.waiting is None)
            image = None

    def _deliver(self, item, image):
        try:
            with self.condition:
                valid = not self.closed and item[0] == self.generation
            if valid:
                self.deliver(*item, image)
        finally:
            with self.condition:
                self.waiting = None
                self.condition.notify_all()
        return False
