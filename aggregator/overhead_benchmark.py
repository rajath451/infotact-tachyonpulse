"""Runtime overhead benchmark suite for TachyonPulse Role 3 (NFR-01 < 2% target)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import inspect
import statistics
import time
from typing import Any

from aggregator.performance_analyzer import PerformanceAnalyzer
from aggregator.profiler_session import ProfilerSession
from aggregator.snapshot_processor import SnapshotProcessor
from aggregator.window_aggregator import WindowAggregator
from sampler.async_profiler import VALID_MODES


async def _simulated_endpoint() -> int:
    """Simulated async request handler performing I/O wait and light CPU work without blocking."""
    await asyncio.sleep(0.25)
    return sum(idx * idx for idx in range(500))


async def default_async_workload() -> list[int]:
    """Concurrent batch of 16 non-blocking async endpoints simulating FastAPI traffic."""
    return await asyncio.gather(*(_simulated_endpoint() for _ in range(16)))


class OverheadBenchmark:
    """Measures real baseline vs profiled runtime overhead and ingestion throughput."""

    def __init__(
        self,
        max_overhead_pct: float = 2.0,
        mode: str = "wall",
        threshold_ms: float = 20.0,
        critical_ms: float = 50.0,
    ) -> None:
        if max_overhead_pct <= 0:
            raise ValueError("max_overhead_pct must be > 0")
        if mode not in VALID_MODES:
            raise ValueError(f"Unsupported profiling mode {mode!r}")

        self.max_overhead_pct = float(max_overhead_pct)
        self.mode = mode
        self.threshold_ms = float(threshold_ms)
        self.critical_ms = float(critical_ms)
        self.analyzer = PerformanceAnalyzer()

    async def _run_pass(
        self,
        workload_fn: Callable[[], Any],
        iterations: int,
        session: ProfilerSession | None = None,
        sample_every: int = 0,
    ) -> tuple[float, float]:
        """Execute workload_fn for `iterations` steps and return (wall_sec, cpu_sec)."""
        wall_start = time.perf_counter()
        cpu_start = time.process_time()
        for step in range(iterations):
            res = workload_fn()
            if inspect.isawaitable(res):
                await res
            if session is not None and sample_every > 0 and (step + 1) % sample_every == 0:
                session.capture_async_snapshot()
        return (
            max(1e-6, time.perf_counter() - wall_start),
            max(0.0, time.process_time() - cpu_start),
        )

    async def run_async_benchmark(
        self,
        workload_fn: Callable[[], Any] = default_async_workload,
        iterations: int = 4,
        warmup_iterations: int = 1,
        sample_every: int = 2,
        rounds: int = 5,
        track_resources: bool = False,
    ) -> dict[str, Any]:
        """Compare unprofiled baseline vs live ProfilerSession + CoroBlockerHook overhead."""
        if iterations < 1:
            raise ValueError("iterations must be >= 1")
        if warmup_iterations < 0:
            raise ValueError("warmup_iterations must be >= 0")
        if sample_every < 0:
            raise ValueError("sample_every must be >= 0")
        if rounds < 1:
            raise ValueError("rounds must be >= 1")

        if warmup_iterations > 0:
            await self._run_pass(workload_fn=workload_fn, iterations=warmup_iterations)

        baseline_runs: list[float] = []
        profiled_runs: list[float] = []
        round_overheads_pct: list[float] = []
        cpu_deltas_ms: list[float] = []
        last_result: dict[str, Any] = {}

        for _ in range(rounds):
            base_wall, base_cpu = await self._run_pass(workload_fn=workload_fn, iterations=iterations)
            baseline_runs.append(base_wall)

            session = ProfilerSession(
                mode=self.mode,
                threshold_ms=self.threshold_ms,
                critical_ms=self.critical_ms,
            )
            # Keep track_resources=False by default so tracemalloc does not inflate NFR-01 timing.
            session.start(track_resources=track_resources)
            try:
                # Measure steady-state runtime overhead across workload execution (exclude teardown).
                prof_wall, prof_cpu = await self._run_pass(
                    workload_fn=workload_fn,
                    iterations=iterations,
                    session=session,
                    sample_every=sample_every,
                )
                profiled_runs.append(prof_wall)
                round_overheads_pct.append(round(((prof_wall - base_wall) / base_wall) * 100.0, 3))
                cpu_deltas_ms.append(round((prof_cpu - base_cpu) * 1000.0, 3))
                last_result = session.stop()
            except Exception:
                session.stop()
                raise

        # Evaluate NFR-01 strictly on the paired per-round median overhead (avoids cross-round drift).
        baseline_sec = statistics.median(baseline_runs)
        profiled_sec = statistics.median(profiled_runs)
        overhead = self.analyzer.measure_overhead(
            baseline_duration_sec=baseline_sec,
            profiled_duration_sec=profiled_sec,
            max_overhead_pct=self.max_overhead_pct,
        )
        paired_median_pct = round(statistics.median(round_overheads_pct), 3)
        overhead["unpaired_overhead_pct"] = overhead["overhead_pct"]
        overhead["overhead_pct"] = paired_median_pct
        overhead["within_budget"] = paired_median_pct <= self.max_overhead_pct
        min_overhead_pct = round(min(round_overheads_pct), 3)
        total_samples = sum(int(item["sample_count"]) for item in last_result["aggregates"])

        return {
            **overhead,
            "min_overhead_pct": min_overhead_pct,
            "round_overheads_pct": round_overheads_pct,
            "median_cpu_delta_ms": round(statistics.median(cpu_deltas_ms), 3),
            "mode": self.mode,
            "iterations": iterations,
            "rounds": rounds,
            "sample_every": sample_every,
            "samples_captured": total_samples,
            "alerts_captured": len(last_result["alerts"]),
            "resource_metrics": last_result["resource_metrics"],
        }

    def run_ingestion_benchmark(
        self,
        line_count: int = 10000,
        pid: int = 1001,
    ) -> dict[str, Any]:
        """Benchmark SnapshotProcessor + WindowAggregator throughput on folded stack lines."""
        if line_count < 1:
            raise ValueError("line_count must be >= 1")
        if pid < 1:
            raise ValueError("pid must be >= 1")

        sample_lines = [
            f"tid:{100 + (idx % 4)};uvicorn.run;fastapi.routing.app;endpoint_{idx % 25} {(idx % 3) + 1}"
            for idx in range(line_count)
        ]

        processor = SnapshotProcessor()
        window = WindowAggregator(pid=pid, mode=self.mode, window_seconds=2.0, processor=processor)

        t0 = time.perf_counter()
        parsed_count = window.add_folded_lines(sample_lines)
        flushed = window.flush(include_status=True, status="running")
        elapsed_sec = max(1e-6, time.perf_counter() - t0)

        return {
            "lines_processed": parsed_count,
            "unique_stacks": len(flushed["aggregates"]),
            "total_samples": flushed["total_samples"],
            "elapsed_ms": round(elapsed_sec * 1000.0, 3),
            "lines_per_sec": round(parsed_count / elapsed_sec, 1),
        }
