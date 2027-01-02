"""Coroutine blocker hook via sys.monitoring (PEP 669, Python 3.12+) on Python 3.15."""

from __future__ import annotations

from collections import deque
import os
import sys
import threading
import time
from types import CodeType
from typing import Any

from sampler.async_profiler import utc_now_iso

_COROUTINE_FLAGS = 0x180  # CO_COROUTINE (0x80) | CO_ITERABLE_COROUTINE (0x100)


def _find_free_tool_id() -> int:
    """Return an unused sys.monitoring tool ID (1..5)."""
    for tool_id in (1, 2, 3, 4, 5):
        if sys.monitoring.get_tool(tool_id) is None:
            return tool_id
    raise RuntimeError("No free sys.monitoring tool ID available (all 1..5 in use)")


def _format_code(code: CodeType) -> str:
    """Format a coroutine code object consistently as filename:func:lineno."""
    return f"{os.path.basename(code.co_filename)}:{code.co_name}:{code.co_firstlineno}"


def strip_frame_line(label: str) -> str:
    """Return `filename:func` without trailing `:lineno` so alerts match live sampled frames."""
    clean = label.strip()
    parts = clean.rsplit(":", 1)
    if len(parts) == 2 and parts[1].isdigit() and parts[0]:
        return parts[0]
    return clean


class BlockerCooldownTracker:
    """Tracks per-coroutine blocker occurrences and throttles repeated alert emissions."""

    def __init__(self, cooldown_ms: float = 0.0) -> None:
        if cooldown_ms < 0:
            raise ValueError("cooldown_ms must be >= 0")
        self.cooldown_ns = int(float(cooldown_ms) * 1_000_000)
        self.suppressed_count = 0
        self._stats: dict[str, dict[str, Any]] = {}
        self._last_emit_ns: dict[str, int] = {}

    def record_and_should_emit(
        self,
        coroutine: str,
        duration_ms: float,
        now_ns: int | None = None,
    ) -> bool:
        """Record a threshold breach and return True if an alert should be emitted now."""
        ts_ns = time.perf_counter_ns() if now_ns is None else now_ns
        entry = self._stats.get(coroutine)
        if entry is None:
            entry = {
                "coroutine": coroutine,
                "total_blocks": 0,
                "emitted_alerts": 0,
                "suppressed_alerts": 0,
                "max_duration_ms": 0.0,
            }
            self._stats[coroutine] = entry

        entry["total_blocks"] += 1
        rounded = round(float(duration_ms), 3)
        if rounded > entry["max_duration_ms"]:
            entry["max_duration_ms"] = rounded

        if self.cooldown_ns > 0:
            last_ns = self._last_emit_ns.get(coroutine)
            if last_ns is not None and (ts_ns - last_ns) < self.cooldown_ns:
                entry["suppressed_alerts"] += 1
                self.suppressed_count += 1
                return False

        entry["emitted_alerts"] += 1
        self._last_emit_ns[coroutine] = ts_ns
        return True

    def summary(self) -> list[dict[str, Any]]:
        """Return per-coroutine offender stats sorted by total_blocks descending."""
        rows = [dict(item) for item in self._stats.values()]
        rows.sort(key=lambda item: (-item["total_blocks"], -item["max_duration_ms"], item["coroutine"]))
        return rows


class CoroBlockerHook:
    """Tracks per-coroutine execution slices via sys.monitoring to catch >threshold_ms stalls."""

    def __init__(
        self,
        pid: int | None = None,
        threshold_ms: float = 20.0,
        critical_ms: float = 50.0,
        cooldown_ms: float = 0.0,
        record_slices: bool = True,
    ) -> None:
        resolved_pid = os.getpid() if pid is None else pid
        if resolved_pid < 1:
            raise ValueError("pid must be >= 1")
        if threshold_ms <= 0:
            raise ValueError("threshold_ms must be > 0")
        if critical_ms < threshold_ms:
            raise ValueError("critical_ms must be >= threshold_ms")
        if cooldown_ms < 0:
            raise ValueError("cooldown_ms must be >= 0")

        self.pid = resolved_pid
        self.threshold_ms = float(threshold_ms)
        self.critical_ms = float(critical_ms)
        self.cooldown_ms = float(cooldown_ms)
        self.record_slices = bool(record_slices)
        self._threshold_ns = int(self.threshold_ms * 1_000_000)

        self.alerts: list[dict[str, Any]] = []
        self.slice_durations_ms: deque[float] = deque(maxlen=100_000)
        self._cooldown = BlockerCooldownTracker(cooldown_ms=self.cooldown_ms)

        self._tool_id: int | None = None
        self._active = False
        self._lock = threading.Lock()
        self._local = threading.local()

    @property
    def suppressed_count(self) -> int:
        """Number of duplicate threshold breaches suppressed while within cooldown_ms."""
        with self._lock:
            return self._cooldown.suppressed_count

    def get_offender_summary(self) -> list[dict[str, Any]]:
        """Return per-coroutine block counts and peak stall duration."""
        with self._lock:
            return self._cooldown.summary()

    def _stack(self) -> list[list[Any]]:
        try:
            return self._local.coro_stack
        except AttributeError:
            stack: list[list[Any]] = []
            self._local.coro_stack = stack
            return stack

    def _on_enter(self, code: CodeType, _offset: int) -> Any:
        if not (code.co_flags & _COROUTINE_FLAGS):
            return sys.monitoring.DISABLE
        # Entry tuple: [code, start_ns, child_ns]
        self._stack().append([code, time.perf_counter_ns(), 0])
        return None

    def _on_exit(self, code: CodeType, _offset: int, _extra: Any = None) -> Any:
        if not (code.co_flags & _COROUTINE_FLAGS):
            return sys.monitoring.DISABLE

        stack = self._stack()
        if not stack or stack[-1][0] is not code:
            return None

        _, start_ns, child_ns = stack.pop()
        now_ns = time.perf_counter_ns()
        total_ns = max(0, now_ns - start_ns)
        self_ns = max(0, total_ns - child_ns)

        # Attribute total elapsed time as child time for the enclosing coroutine.
        if stack:
            stack[-1][2] += total_ns

        if self.record_slices:
            rounded_ms = round(self_ns / 1_000_000.0, 3)
            # CPython list.append is atomic; reserve lock acquisition for >threshold stalls.
            self.slice_durations_ms.append(rounded_ms)

        if self_ns > self._threshold_ns:
            rounded_ms = round(self_ns / 1_000_000.0, 3)
            coro_label = _format_code(code)
            culprit_label = strip_frame_line(coro_label)
            parent_labels = [strip_frame_line(_format_code(entry[0])) for entry in stack]
            stack_path = ";".join([*parent_labels, culprit_label]) if parent_labels else culprit_label
            with self._lock:
                if self._cooldown.record_and_should_emit(coro_label, rounded_ms, now_ns=now_ns):
                    severity = "critical" if rounded_ms >= self.critical_ms else "warning"
                    self.alerts.append(
                        {
                            "type": "blocker_alert",
                            "timestamp": utc_now_iso(),
                            "pid": self.pid,
                            "duration_ms": rounded_ms,
                            "threshold_ms": self.threshold_ms,
                            "coroutine": coro_label,
                            "culprit": culprit_label,
                            "stack": stack_path,
                            "message": (
                                f"Event loop blocked for {rounded_ms:.2f}ms "
                                f"(threshold {self.threshold_ms:.2f}ms) in {coro_label}"
                            ),
                            "severity": severity,
                        }
                    )
        return None

    def _on_throw(self, code: CodeType, offset: int, _exc: Any = None) -> Any:
        """Coroutine resumed by an exception, e.g. cancellation. Must not return DISABLE."""
        if code.co_flags & _COROUTINE_FLAGS:
            self._on_enter(code, offset)
        return None

    def _on_unwind(self, code: CodeType, offset: int, exc: Any = None) -> Any:
        """Handle PY_UNWIND safely; CPython 3.12+ forbids returning DISABLE from exception unwinds."""
        result = self._on_exit(code, offset, exc)
        return None if result is sys.monitoring.DISABLE else result

    def to_websocket_message(self, alert: dict[str, Any]) -> dict[str, Any]:
        """Wrap a blocker_alert dict into a schema-compliant websocketMessage envelope."""
        return {
            "event": "blocker_alert",
            "timestamp": alert["timestamp"],
            "data": alert,
        }

    def start(self) -> None:
        """Register sys.monitoring coroutine events and begin tracking execution slices."""
        if self._active:
            return

        tool_id = _find_free_tool_id()
        sys.monitoring.use_tool_id(tool_id, "tachyonpulse_blocker_hook")

        ev = sys.monitoring.events
        events = (
            ev.PY_START | ev.PY_RESUME | ev.PY_THROW | ev.PY_YIELD | ev.PY_RETURN | ev.PY_UNWIND
        )

        sys.monitoring.register_callback(tool_id, ev.PY_START, self._on_enter)
        sys.monitoring.register_callback(tool_id, ev.PY_RESUME, self._on_enter)
        sys.monitoring.register_callback(tool_id, ev.PY_THROW, self._on_throw)
        sys.monitoring.register_callback(tool_id, ev.PY_YIELD, self._on_exit)
        sys.monitoring.register_callback(tool_id, ev.PY_RETURN, self._on_exit)
        sys.monitoring.register_callback(tool_id, ev.PY_UNWIND, self._on_unwind)
        sys.monitoring.set_events(tool_id, events)

        self._tool_id = tool_id
        self._active = True

    def stop(self) -> list[dict[str, Any]]:
        """Disable monitoring callbacks, release tool ID, and return captured alerts."""
        if not self._active or self._tool_id is None:
            return list(self.alerts)

        tool_id = self._tool_id
        ev = sys.monitoring.events
        try:
            sys.monitoring.set_events(tool_id, ev.NO_EVENTS)
            for event_flag in (
                ev.PY_START, ev.PY_RESUME, ev.PY_THROW, ev.PY_YIELD, ev.PY_RETURN, ev.PY_UNWIND
            ):
                sys.monitoring.register_callback(tool_id, event_flag, None)
        finally:
            sys.monitoring.free_tool_id(tool_id)
            self._tool_id = None
            self._active = False

        with self._lock:
            return list(self.alerts)

    def __enter__(self) -> CoroBlockerHook:
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.stop()
