"""Event-loop blocker detector for identifying synchronous stalls in async tasks."""

from __future__ import annotations

import asyncio
import os
import sys
import threading
import time
from typing import Any

from sampler.async_profiler import utc_now_iso
from sampler.blocker_hook import BlockerCooldownTracker, strip_frame_line


def _extract_stack_from_frame(frame: Any) -> tuple[str, str]:
    """Walk a live Python stack frame and return `(coroutine_with_line, semicolon_delimited_stack)`."""
    coro_candidates: list[str] = []
    all_frames: list[str] = []
    cur = frame
    while cur is not None:
        code = cur.f_code
        label = f"{os.path.basename(code.co_filename)}:{code.co_name}:{cur.f_lineno}"
        all_frames.append(strip_frame_line(label))
        # CO_COROUTINE (0x80) or CO_ITERABLE_COROUTINE (0x100) marks async functions.
        if code.co_flags & 0x180:
            coro_candidates.append(label)
        cur = cur.f_back

    if coro_candidates:
        culprit = coro_candidates[0]
    elif frame is not None:
        code = frame.f_code
        culprit = f"{os.path.basename(code.co_filename)}:{code.co_name}:{frame.f_lineno}"
    else:
        culprit = "unknown_coroutine"

    if all_frames:
        # Order frames outermost -> innermost to match stack_aggregates format.
        all_frames.reverse()
        return culprit, ";".join(all_frames)
    return culprit, strip_frame_line(culprit)


def _extract_coroutine_from_frame(frame: Any) -> str:
    """Walk a live Python stack frame to identify the innermost async coroutine."""
    culprit, _ = _extract_stack_from_frame(frame)
    return culprit


class EventLoopBlockerDetector:
    """Detects event-loop stalls exceeding threshold_ms and emits blocker_alert events."""

    def __init__(
        self,
        pid: int | None = None,
        threshold_ms: float = 20.0,
        critical_ms: float = 50.0,
        probe_interval_ms: float = 5.0,
        cooldown_ms: float = 0.0,
    ) -> None:
        resolved_pid = os.getpid() if pid is None else pid
        if resolved_pid < 1:
            raise ValueError("pid must be >= 1")
        if threshold_ms <= 0:
            raise ValueError("threshold_ms must be > 0")
        if critical_ms < threshold_ms:
            raise ValueError("critical_ms must be >= threshold_ms")
        if probe_interval_ms <= 0:
            raise ValueError("probe_interval_ms must be > 0")
        if cooldown_ms < 0:
            raise ValueError("cooldown_ms must be >= 0")

        self.pid = resolved_pid
        self.threshold_ms = float(threshold_ms)
        self.critical_ms = float(critical_ms)
        self.probe_interval_ms = float(probe_interval_ms)
        self.cooldown_ms = float(cooldown_ms)

        self.alerts: list[dict[str, Any]] = []
        self.lag_samples_ms: list[float] = []
        self._cooldown = BlockerCooldownTracker(cooldown_ms=self.cooldown_ms)

        self._running = False
        self._stop_event = threading.Event()
        self._loop_thread_id: int | None = None
        self._last_tick: float = 0.0
        self._captured_culprit: str | None = None
        self._captured_stack: str | None = None
        self._lock = threading.Lock()
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._watchdog_thread: threading.Thread | None = None

    def classify_severity(self, duration_ms: float) -> str:
        """Return 'critical' when duration_ms meets critical_ms, else 'warning'."""
        return "critical" if duration_ms >= self.critical_ms else "warning"

    def build_alert(
        self,
        coroutine: str,
        duration_ms: float,
        timestamp: str | None = None,
        stack: str | None = None,
        culprit: str | None = None,
    ) -> dict[str, Any]:
        """Build a blocker_alert object conforming to docs/schema.json."""
        if not coroutine:
            raise ValueError("coroutine must be a non-empty string")
        if duration_ms <= 0:
            raise ValueError("duration_ms must be > 0")

        rounded_ms = round(float(duration_ms), 3)
        severity = self.classify_severity(rounded_ms)
        resolved_culprit = (
            strip_frame_line(culprit)
            if culprit and culprit.strip()
            else strip_frame_line(coroutine)
        )
        resolved_stack = (
            ";".join(strip_frame_line(part) for part in stack.split(";") if part.strip())
            if stack and stack.strip()
            else resolved_culprit
        )
        return {
            "type": "blocker_alert",
            "timestamp": timestamp or utc_now_iso(),
            "pid": self.pid,
            "duration_ms": rounded_ms,
            "threshold_ms": self.threshold_ms,
            "coroutine": coroutine,
            "culprit": resolved_culprit,
            "stack": resolved_stack,
            "message": (
                f"Event loop blocked for {rounded_ms:.2f}ms "
                f"(threshold {self.threshold_ms:.2f}ms) in {coroutine}"
            ),
            "severity": severity,
        }

    def to_websocket_message(self, alert: dict[str, Any]) -> dict[str, Any]:
        """Wrap a blocker_alert dict into a schema-compliant websocketMessage envelope."""
        return {
            "event": "blocker_alert",
            "timestamp": alert["timestamp"],
            "data": alert,
        }

    @property
    def suppressed_count(self) -> int:
        """Number of duplicate threshold breaches suppressed while within cooldown_ms."""
        with self._lock:
            return self._cooldown.suppressed_count

    def get_offender_summary(self) -> list[dict[str, Any]]:
        """Return per-coroutine block counts and peak stall duration."""
        with self._lock:
            return self._cooldown.summary()

    def record_block(
        self,
        coroutine: str,
        duration_ms: float,
        stack: str | None = None,
        culprit: str | None = None,
    ) -> dict[str, Any] | None:
        """Record a measured lag duration and emit an alert if it exceeds threshold_ms."""
        self.lag_samples_ms.append(round(float(duration_ms), 3))
        if duration_ms <= self.threshold_ms:
            return None
        with self._lock:
            should_emit = self._cooldown.record_and_should_emit(coroutine, duration_ms)
        if not should_emit:
            return None
        alert = self.build_alert(
            coroutine=coroutine,
            duration_ms=duration_ms,
            stack=stack,
            culprit=culprit,
        )
        self.alerts.append(alert)
        return alert

    def _watchdog_loop(self) -> None:
        """Inspect the event-loop thread stack from a helper thread during stalls."""
        sleep_sec = max(self.probe_interval_ms / 1000.0, 0.002)
        while not self._stop_event.wait(sleep_sec):
            with self._lock:
                last_tick = self._last_tick
                loop_tid = self._loop_thread_id
                already_captured = self._captured_culprit is not None

            if not last_tick or loop_tid is None or already_captured:
                continue

            elapsed_ms = (time.perf_counter() - last_tick) * 1000.0
            if elapsed_ms > self.threshold_ms:
                frame = sys._current_frames().get(loop_tid)
                if frame is not None:
                    culprit, captured_stack = _extract_stack_from_frame(frame)
                    with self._lock:
                        if self._captured_culprit is None:
                            self._captured_culprit = culprit
                            self._captured_stack = captured_stack

    async def _heartbeat(self) -> None:
        """Measure actual loop scheduling lag between consecutive sleep ticks."""
        interval_sec = self.probe_interval_ms / 1000.0
        while self._running:
            with self._lock:
                self._last_tick = time.perf_counter()
                self._captured_culprit = None
                self._captured_stack = None

            t0 = time.perf_counter()
            await asyncio.sleep(interval_sec)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            lag_ms = max(0.0, elapsed_ms - self.probe_interval_ms)

            with self._lock:
                culprit = self._captured_culprit
                captured_stack = self._captured_stack

            if lag_ms > self.threshold_ms:
                if culprit is None:
                    culprit = self._guess_running_task_name()
                self.record_block(
                    coroutine=culprit,
                    duration_ms=lag_ms,
                    stack=captured_stack or culprit,
                    culprit=culprit,
                )
            else:
                self.lag_samples_ms.append(round(lag_ms, 3))

    def _guess_running_task_name(self) -> str:
        """Fallback coroutine identifier from unfinished tasks on the current loop."""
        try:
            loop = asyncio.get_running_loop()
            for task in asyncio.all_tasks(loop):
                if task is not self._heartbeat_task and not task.done():
                    coro = task.get_coro()
                    code = getattr(coro, "cr_code", None)
                    if code is not None:
                        return f"{os.path.basename(code.co_filename)}:{code.co_name}"
                    return task.get_name()
        except RuntimeError:
            pass
        return "event_loop_stall"

    def start(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        """Start background heartbeat + watchdog monitoring on the active event loop."""
        if self._running:
            return
        target_loop = loop or asyncio.get_running_loop()
        self._running = True
        self._stop_event.clear()
        with self._lock:
            self._loop_thread_id = threading.get_ident()
            self._last_tick = time.perf_counter()
            self._captured_culprit = None

        self._watchdog_thread = threading.Thread(
            target=self._watchdog_loop,
            name="tachyonpulse-blocker-watchdog",
            daemon=True,
        )
        self._watchdog_thread.start()
        self._heartbeat_task = target_loop.create_task(
            self._heartbeat(),
            name="tachyonpulse-blocker-heartbeat",
        )

    async def stop(self) -> list[dict[str, Any]]:
        """Stop monitoring cleanly and return all captured blocker alerts."""
        if not self._running:
            return list(self.alerts)

        self._running = False
        self._stop_event.set()

        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
            try:
                await self._heartbeat_task
            except asyncio.CancelledError:
                pass
            self._heartbeat_task = None

        if self._watchdog_thread is not None:
            self._watchdog_thread.join(timeout=1.0)
            self._watchdog_thread = None

        return list(self.alerts)
