"""Unified ProfilerSession orchestrating sampling, blocker hook, windowing, and reporting."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Iterable
import os
from pathlib import Path
from typing import Any

from aggregator.performance_analyzer import PerformanceAnalyzer, ResourceTracker
from aggregator.snapshot_processor import SnapshotProcessor
from aggregator.window_aggregator import WindowAggregator
from sampler.async_profiler import VALID_MODES, AsyncStackProfiler
from sampler.blocker_hook import CoroBlockerHook
from sampler.hang_snapshot import HangSnapshotDumper


class ProfilerSession:
    """Master controller coordinating sampling, blocker detection, windowing, and hang dumps."""

    def __init__(
        self,
        pid: int | None = None,
        mode: str = "wall",
        threshold_ms: float = 20.0,
        critical_ms: float = 50.0,
        window_seconds: float = 2.0,
    ) -> None:
        resolved_pid = os.getpid() if pid is None else pid
        if resolved_pid < 1:
            raise ValueError("pid must be >= 1")
        if mode not in VALID_MODES:
            raise ValueError(f"Unsupported profiling mode {mode!r}")

        self.pid = resolved_pid
        self.mode = mode
        self.profiler = AsyncStackProfiler(pid=resolved_pid, mode=mode)
        self.hook = CoroBlockerHook(
            pid=resolved_pid,
            threshold_ms=threshold_ms,
            critical_ms=critical_ms,
        )
        self.processor = SnapshotProcessor()
        self.window = WindowAggregator(
            pid=resolved_pid,
            mode=mode,
            window_seconds=window_seconds,
            processor=self.processor,
        )
        self.analyzer = PerformanceAnalyzer()
        self.resource_tracker = ResourceTracker()
        self.hang_dumper = HangSnapshotDumper(pid=resolved_pid)

        self._active = False
        self._tracking_resources = False
        self._session_samples: deque[dict[str, Any]] = deque(maxlen=50_000)
        self._session_alerts: deque[dict[str, Any]] = deque(maxlen=5_000)
        self._last_resource_metrics: dict[str, float] | None = None

    def start(self, track_resources: bool = True) -> None:
        """Start sys.monitoring blocker detection and optional CPU/memory tracking."""
        if self._active:
            return
        self.hook.start()
        self._tracking_resources = bool(track_resources)
        if self._tracking_resources:
            self.resource_tracker.start()
        self._active = True

    def _drain_hook_alerts(self) -> list[dict[str, Any]]:
        """Move newly captured blocker alerts from CoroBlockerHook into the active window."""
        new_alerts = list(self.hook.alerts)
        self.hook.alerts.clear()
        for alert in new_alerts:
            self.window.add_alert(alert)
            self._session_alerts.append(alert)
        return new_alerts

    def capture_async_snapshot(
        self,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> list[dict[str, Any]]:
        """Sample unfinished asyncio tasks on the active loop and queue them."""
        samples = self.profiler.sample_once(loop=loop)
        if samples:
            self.window.add_samples(samples)
            self._session_samples.extend(samples)
        return samples

    def ingest_folded_lines(self, lines: str | Iterable[str]) -> int:
        """Parse external folded stack lines and queue them into the session."""
        parsed = self.processor.parse_folded_lines(
            lines=lines,
            pid=self.pid,
            mode=self.mode,
        )
        if parsed:
            self.window.add_samples(parsed)
            self._session_samples.extend(parsed)
        return len(parsed)

    def flush_window(
        self,
        include_status: bool = True,
        status: str = "running",
    ) -> dict[str, Any]:
        """Flush buffered samples and alerts into schema-valid WebSocket messages."""
        self._drain_hook_alerts()
        return self.window.flush(include_status=include_status, status=status)

    def capture_hang_dump(
        self,
        reason: str = "health_check_timeout",
        output_dir: str | Path | None = None,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> dict[str, Any]:
        """Capture (and optionally save) a one-shot thread and coroutine hang dump."""
        snapshot = self.hang_dumper.capture_snapshot(reason=reason, loop=loop)
        saved_path = (
            str(self.hang_dumper.save_snapshot(snapshot, output_dir))
            if output_dir is not None
            else None
        )
        return {"snapshot": snapshot, "saved_path": saved_path}

    def stop(
        self,
        baseline_duration_sec: float | None = None,
        profiled_duration_sec: float | None = None,
    ) -> dict[str, Any]:
        """Stop monitoring, flush final batch, and compute the unified performance report."""
        if self._active:
            self.hook.stop()
            if self._tracking_resources:
                self._last_resource_metrics = self.resource_tracker.stop()
                self._tracking_resources = False
            self._active = False

        final_batch = self.flush_window(include_status=True, status="stopped")
        session_aggregates = self.processor.process_samples(
            list(self._session_samples),
            pid=self.pid,
            mode=self.mode,
        )

        overhead = None
        if baseline_duration_sec is not None and profiled_duration_sec is not None:
            overhead = self.analyzer.measure_overhead(
                baseline_duration_sec=baseline_duration_sec,
                profiled_duration_sec=profiled_duration_sec,
            )

        report = self.analyzer.analyze(
            aggregates=session_aggregates,
            blocker_alerts=list(self._session_alerts),
            lag_samples_ms=list(self.hook.slice_durations_ms),
            overhead_result=overhead,
            resource_metrics=self._last_resource_metrics,
        )

        return {
            "aggregates": session_aggregates,
            "alerts": list(self._session_alerts),
            "messages": final_batch["messages"],
            "report": report,
            "resource_metrics": self._last_resource_metrics,
        }

    def __enter__(self) -> ProfilerSession:
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.stop()
