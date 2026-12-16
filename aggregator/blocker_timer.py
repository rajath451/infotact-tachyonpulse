"""Monotonic sys.monitoring timing hook wrapper for Week 2 Day 1 (FR-04)."""

from __future__ import annotations

from dataclasses import dataclass
import os
import time
from typing import Any

from sampler.async_profiler import utc_now_iso
from sampler.blocker_hook import CoroBlockerHook


@dataclass(frozen=True)
class CoroTimingEvent:
    """Measured synchronous execution slice inside an async coroutine."""

    coroutine: str
    duration_ms: float
    timestamp: str
    pid: int


class BlockerTimer:
    """High-resolution monotonic timing hook using sys.monitoring (PEP 669, Python 3.12+)."""

    def __init__(
        self,
        pid: int | None = None,
        threshold_ms: float = 20.0,
        critical_ms: float = 50.0,
        cooldown_ms: float = 0.0,
    ) -> None:
        resolved_pid = os.getpid() if pid is None else pid
        self.pid = resolved_pid
        self.hook = CoroBlockerHook(
            pid=resolved_pid,
            threshold_ms=threshold_ms,
            critical_ms=critical_ms,
            cooldown_ms=cooldown_ms,
        )
        self._manual_events: list[CoroTimingEvent] = []

    def start(self) -> None:
        """Activate sys.monitoring PY_START/PY_RESUME/PY_YIELD/PY_RETURN/PY_UNWIND hooks."""
        self.hook.start()

    def stop(self) -> list[CoroTimingEvent]:
        """Deactivate hooks cleanly and return captured monotonic timing events."""
        self.hook.stop()
        return self.get_events()

    def measure_monotonic_ns(self) -> int:
        """Return current high-resolution monotonic clock reading in nanoseconds."""
        return time.perf_counter_ns()

    def record_slice(self, coroutine: str, duration_ms: float) -> CoroTimingEvent:
        """Record a measured coroutine slice duration explicitly for pipeline testing."""
        if not coroutine or not coroutine.strip():
            raise ValueError("coroutine must be a non-empty string")
        if duration_ms <= 0:
            raise ValueError("duration_ms must be > 0")
        event = CoroTimingEvent(
            coroutine=coroutine.strip(),
            duration_ms=round(float(duration_ms), 3),
            timestamp=utc_now_iso(),
            pid=self.pid,
        )
        self._manual_events.append(event)
        return event

    def get_events(self) -> list[CoroTimingEvent]:
        """Return captured timing events from both live sys.monitoring alerts and manual slices."""
        hook_events = [
            CoroTimingEvent(
                coroutine=alert["coroutine"],
                duration_ms=float(alert["duration_ms"]),
                timestamp=str(alert["timestamp"]),
                pid=int(alert["pid"]),
            )
            for alert in self.hook.alerts
        ]
        return [*self._manual_events, *hook_events]

    @property
    def slice_durations_ms(self) -> list[float]:
        """All recorded coroutine slice durations in milliseconds."""
        return list(self.hook.slice_durations_ms)

    def __enter__(self) -> BlockerTimer:
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.stop()
