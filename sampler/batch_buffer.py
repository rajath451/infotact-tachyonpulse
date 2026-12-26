"""Non-blocking batch buffer that flushes stack samples on a fixed cadence."""
import threading


class BatchBuffer:
    """add() never waits on the consumer. A background thread flushes."""

    def __init__(self, flush_fn, max_items=10000, interval=1.0):
        if max_items <= 0 or interval <= 0:
            raise ValueError("max_items and interval must be greater than 0")
        self._flush_fn = flush_fn
        self.max_items = max_items
        self.interval = interval
        self._items = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self.dropped = 0
        self.errors = 0
        self.flushed = 0

    def add(self, lines):
        """Queue lines. If over capacity, drop the oldest and count them."""
        with self._lock:
            self._items.extend(lines)
            extra = len(self._items) - self.max_items
            if extra > 0:
                del self._items[:extra]
                self.dropped += extra

    def pending(self):
        with self._lock:
            return len(self._items)

    def flush(self):
        """Send everything queued. Returns items sent. Never raises."""
        with self._lock:
            batch, self._items = self._items, []
        if not batch:
            return 0
        try:
            self._flush_fn(batch)
        except Exception:
            self.errors += 1
            return 0
        self.flushed += len(batch)
        return len(batch)

    def _run(self):
        while not self._stop.wait(self.interval):
            self.flush()

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        """Stop the thread, then flush whatever is left."""
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=self.interval + 5)
        self.flush()