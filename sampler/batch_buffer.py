"""Thread-safe batch buffer for sampler records."""

import threading
import time
from typing import Any, Callable


class BatchBuffer:
    """Buffers items and flushes them when max_items or interval is reached."""

    def __init__(
        self,
        flush_fn: Callable[[list[Any]], Any],
        max_items: int = 1000,
        interval: float = 2.0,
    ) -> None:
        if max_items <= 0:
            raise ValueError("max_items must be > 0")
        if interval <= 0:
            raise ValueError("interval must be > 0")

        self._flush_fn = flush_fn
        self.max_items = int(max_items)
        self.interval = float(interval)
        self._items: list[Any] = []
        self._last_flush = time.monotonic()
        self._lock = threading.Lock()

    @property
    def size(self) -> int:
        """Return the number of currently buffered items."""
        with self._lock:
            return len(self._items)

    def add(self, item: Any) -> bool:
        """Add an item and flush automatically if size or interval threshold is met."""
        to_flush: list[Any] | None = None
        with self._lock:
            self._items.append(item)
            elapsed = time.monotonic() - self._last_flush
            if len(self._items) >= self.max_items or elapsed >= self.interval:
                to_flush = self._items
                self._items = []
                self._last_flush = time.monotonic()

        if to_flush is not None:
            self._flush_fn(to_flush)
            return True
        return False

    def flush(self) -> int:
        """Flush all currently buffered items immediately and return the count flushed."""
        with self._lock:
            if not self._items:
                self._last_flush = time.monotonic()
                return 0
            to_flush = self._items
            self._items = []
            self._last_flush = time.monotonic()

        self._flush_fn(to_flush)
        return len(to_flush)

    def close(self) -> int:
        """Flush any remaining buffered items on shutdown."""
        return self.flush()
