"""Structured JSON blocker alert emitter conforming to docs/schema.json (Week 2 Day 3)."""

from __future__ import annotations

from collections.abc import Callable, Iterable
import json
import os
from typing import Any

from aggregator.blocker_timer import CoroTimingEvent
from sampler.blocker_detector import EventLoopBlockerDetector


def parse_coroutine_location(coroutine: str) -> dict[str, Any]:
    """Parse 'file:func:line' coroutine labels cleanly into file, function, and line parts."""
    parts = coroutine.split(":")
    file_name = parts[0] if parts and parts[0] else "<unknown>"
    func_name = parts[1] if len(parts) >= 2 and parts[1] else file_name
    line_no: int | None = None
    if len(parts) >= 3 and parts[2].isdigit():
        line_no = int(parts[2])
    return {"file": file_name, "function": func_name, "line": line_no}


class AlertEmitter:
    """Formats filtered blockers into schema-compliant blocker_alert and WebSocket JSON payloads."""

    def __init__(
        self,
        pid: int | None = None,
        threshold_ms: float = 20.0,
        critical_ms: float = 50.0,
        sink_fn: Callable[[list[dict[str, Any]]], Any] | None = None,
    ) -> None:
        resolved_pid = os.getpid() if pid is None else pid
        self._detector = EventLoopBlockerDetector(
            pid=resolved_pid,
            threshold_ms=threshold_ms,
            critical_ms=critical_ms,
        )
        self.pid = self._detector.pid
        self.threshold_ms = self._detector.threshold_ms
        self.critical_ms = self._detector.critical_ms
        self.sink_fn = sink_fn
        self.emitted_alerts: list[dict[str, Any]] = []
        self.errors_caught = 0
        self.last_error: str | None = None

    def format_alert(
        self,
        coroutine: str,
        duration_ms: float,
        timestamp: str | None = None,
        stack: str | None = None,
        culprit: str | None = None,
    ) -> dict[str, Any]:
        """Build a schema-valid blocker_alert dict matching docs/schema.json."""
        alert = self._detector.build_alert(
            coroutine=coroutine,
            duration_ms=duration_ms,
            timestamp=timestamp,
            stack=stack,
            culprit=culprit,
        )
        return alert

    def describe_location(self, coroutine: str) -> dict[str, Any]:
        """Expose parsed function name, file, and line metadata for diagnostic UIs."""
        return parse_coroutine_location(coroutine)

    def to_websocket_message(self, alert: dict[str, Any]) -> dict[str, Any]:
        """Wrap a blocker_alert dict into a schema-valid websocketMessage envelope."""
        return self._detector.to_websocket_message(alert)

    def emit_batch(
        self,
        events: Iterable[CoroTimingEvent | dict[str, Any]],
        as_websocket: bool = True,
    ) -> list[dict[str, Any]]:
        """Format events into blocker_alert / websocketMessage payloads and forward to sink_fn."""
        payloads: list[dict[str, Any]] = []
        for item in events:
            if isinstance(item, CoroTimingEvent):
                coro = item.coroutine
                dur_ms = float(item.duration_ms)
                ts = item.timestamp
                stack = item.stack
                culprit = item.culprit
            else:
                coro = str(item["coroutine"])
                dur_ms = float(item["duration_ms"])
                ts = item.get("timestamp")
                stack = item.get("stack")
                culprit = item.get("culprit")

            if dur_ms <= self.threshold_ms:
                continue

            alert = self.format_alert(
                coroutine=coro,
                duration_ms=dur_ms,
                timestamp=ts,
                stack=str(stack) if stack else None,
                culprit=str(culprit) if culprit else None,
            )
            self.emitted_alerts.append(alert)
            payloads.append(self.to_websocket_message(alert) if as_websocket else alert)

        if payloads and self.sink_fn is not None:
            try:
                self.sink_fn(payloads)
            except Exception as exc:  # noqa: BLE001 - NFR-03 fault-tolerant delivery
                self.errors_caught += 1
                self.last_error = f"{type(exc).__name__}:{exc}"
        return payloads

    def emit_json(
        self,
        events: Iterable[CoroTimingEvent | dict[str, Any]],
        as_websocket: bool = True,
    ) -> str:
        """Serialize formatted blocker alerts or WebSocket messages as a JSON string."""
        return json.dumps(self.emit_batch(events, as_websocket=as_websocket))
