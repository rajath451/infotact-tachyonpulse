"""Configurable threshold filter isolating >threshold_ms blocking calls (Week 2 Day 2)."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from aggregator.blocker_timer import CoroTimingEvent
from sampler.blocker_hook import BlockerCooldownTracker, strip_frame_line


class BlockerFilter:
    """Filters coroutine timing events against threshold_ms and optional cooldown_ms."""

    def __init__(
        self,
        threshold_ms: float = 20.0,
        critical_ms: float = 50.0,
        cooldown_ms: float = 0.0,
    ) -> None:
        if threshold_ms <= 0:
            raise ValueError("threshold_ms must be > 0")
        if critical_ms < threshold_ms:
            raise ValueError("critical_ms must be >= threshold_ms")

        self.threshold_ms = float(threshold_ms)
        self.critical_ms = float(critical_ms)
        self.cooldown_ms = float(cooldown_ms)
        self._cooldown = BlockerCooldownTracker(cooldown_ms=self.cooldown_ms)

    def classify_severity(self, duration_ms: float) -> str:
        """Classify a blocking duration as 'critical' or 'warning'."""
        return "critical" if duration_ms >= self.critical_ms else "warning"

    def is_blocking(self, duration_ms: float) -> bool:
        """Return True when duration_ms exceeds the configured threshold_ms."""
        return float(duration_ms) > self.threshold_ms

    def filter_events(
        self,
        events: Iterable[CoroTimingEvent | dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Isolate blocking events above threshold_ms while applying cooldown deduplication."""
        accepted: list[dict[str, Any]] = []
        for item in events:
            if isinstance(item, CoroTimingEvent):
                coro = item.coroutine
                dur_ms = float(item.duration_ms)
                ts = item.timestamp
                pid = int(item.pid)
                stack = item.stack or strip_frame_line(coro)
                culprit = item.culprit or strip_frame_line(coro)
            else:
                coro = str(item["coroutine"])
                dur_ms = float(item["duration_ms"])
                ts = item.get("timestamp")
                pid = int(item.get("pid", 1))
                stack = str(item.get("stack") or item.get("culprit") or strip_frame_line(coro))
                culprit = str(item.get("culprit") or strip_frame_line(coro))

            if not self.is_blocking(dur_ms):
                continue
            if not self._cooldown.record_and_should_emit(coro, dur_ms):
                continue

            accepted.append(
                {
                    "coroutine": coro,
                    "culprit": culprit,
                    "stack": stack,
                    "duration_ms": round(dur_ms, 3),
                    "timestamp": ts,
                    "pid": pid,
                    "severity": self.classify_severity(dur_ms),
                }
            )
        return accepted

    @property
    def suppressed_count(self) -> int:
        """Number of duplicate blocking events throttled within cooldown_ms."""
        return self._cooldown.suppressed_count

    def offender_summary(self) -> list[dict[str, Any]]:
        """Per-coroutine block counts and peak stall duration."""
        return self._cooldown.summary()
