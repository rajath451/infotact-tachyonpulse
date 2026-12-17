"""Rolling 2-second time-window aggregator for WebSocket telemetry batches."""

from __future__ import annotations

from collections.abc import Iterable
import threading
import time
from typing import Any

from aggregator.snapshot_processor import SnapshotProcessor
from sampler.async_profiler import VALID_MODES, utc_now_iso

VALID_STATUSES: frozenset[str] = frozenset(
    {"connected", "disconnected", "running", "stopped", "error"}
)


class WindowAggregator:
    """Collects raw stack samples and blocker alerts into periodic streaming batches."""

    def __init__(
        self,
        pid: int,
        mode: str = "wall",
        window_seconds: float = 2.0,
        processor: SnapshotProcessor | None = None,
    ) -> None:
        if pid < 1:
            raise ValueError("pid must be >= 1")
        if mode not in VALID_MODES:
            raise ValueError(f"Unsupported profiling mode {mode!r}")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be > 0")

        self.pid = int(pid)
        self.mode = mode
        self.window_seconds = float(window_seconds)
        self.processor = processor or SnapshotProcessor()

        self._lock = threading.Lock()
        self._samples: list[dict[str, Any]] = []
        self._alerts: list[dict[str, Any]] = []
        self._window_start = time.monotonic()

    def add_sample(self, sample: dict[str, Any]) -> None:
        """Queue a single folded_stack sample into the active window."""
        with self._lock:
            self._samples.append(sample)

    def add_samples(self, samples: Iterable[dict[str, Any]]) -> None:
        """Queue multiple folded_stack samples into the active window."""
        with self._lock:
            self._samples.extend(samples)

    def add_folded_lines(self, lines: str | Iterable[str]) -> int:
        """Parse raw folded stack text lines and queue them into the active window."""
        parsed = self.processor.parse_folded_lines(lines=lines, pid=self.pid, mode=self.mode)
        with self._lock:
            self._samples.extend(parsed)
        return len(parsed)

    def add_alert(self, alert: dict[str, Any]) -> None:
        """Queue a blocker_alert payload into the active window."""
        with self._lock:
            self._alerts.append(alert)

    def should_flush(self, now: float | None = None) -> bool:
        """Return True when the configured window duration has elapsed."""
        current = time.monotonic() if now is None else now
        with self._lock:
            return (current - self._window_start) >= self.window_seconds

    def build_status_message(self, status: str, message: str) -> dict[str, Any]:
        """Build a schema-compliant websocketMessage with a statusPayload."""
        if status not in VALID_STATUSES:
            raise ValueError(f"Unsupported status {status!r}; expected one of {sorted(VALID_STATUSES)}")

        now_ts = utc_now_iso()
        return {
            "event": "status",
            "timestamp": now_ts,
            "data": {
                "status": status,
                "message": str(message),
                "pid": self.pid,
            },
        }

    def flush(
        self,
        include_status: bool = True,
        status: str = "running",
    ) -> dict[str, Any]:
        """Drain buffered samples/alerts, aggregate stacks, and emit WebSocket batch."""
        with self._lock:
            samples = self._samples
            alerts = self._alerts
            self._samples = []
            self._alerts = []
            self._window_start = time.monotonic()

        aggregates = self.processor.process_samples(samples, pid=self.pid, mode=self.mode)
        messages = self.processor.build_batch_messages(aggregates, alerts)
        if include_status:
            messages.append(
                self.build_status_message(
                    status=status,
                    message=f"Window flushed: {len(aggregates)} unique stacks, {len(alerts)} alerts",
                )
            )

        total_samples = sum(int(item["sample_count"]) for item in aggregates)
        return {
            "aggregates": aggregates,
            "alerts": alerts,
            "messages": messages,
            "total_samples": total_samples,
        }
