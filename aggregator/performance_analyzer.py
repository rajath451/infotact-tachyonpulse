"""Performance analyzer for loop-lag percentiles, hotspots, blockers, and overhead."""

from __future__ import annotations

from collections import Counter
import math
import time
import tracemalloc
from typing import Any


class ResourceTracker:
    """Measures CPU time ratio and Python memory allocation delta across a workload."""

    def __init__(self) -> None:
        self._started_tracemalloc = False
        self._wall_start = 0.0
        self._cpu_start = 0.0
        self._mem_start_bytes = 0
        self.metrics: dict[str, float] | None = None

    def start(self) -> None:
        """Begin capturing CPU, wall, and memory baselines."""
        if not tracemalloc.is_tracing():
            tracemalloc.start()
            self._started_tracemalloc = True
        else:
            tracemalloc.reset_peak()
        current_bytes, _ = tracemalloc.get_traced_memory()
        self._mem_start_bytes = current_bytes
        self._wall_start = time.perf_counter()
        self._cpu_start = time.process_time()

    def stop(self) -> dict[str, float]:
        """Finish capturing metrics and return CPU and memory spike measurements."""
        wall_ms = max(0.001, (time.perf_counter() - self._wall_start) * 1000.0)
        cpu_ms = max(0.0, (time.process_time() - self._cpu_start) * 1000.0)
        current_bytes, peak_bytes = tracemalloc.get_traced_memory()
        if self._started_tracemalloc:
            tracemalloc.stop()
            self._started_tracemalloc = False

        mb = 1024.0 * 1024.0
        delta_mb = (current_bytes - self._mem_start_bytes) / mb
        peak_mb = peak_bytes / mb
        cpu_ratio_pct = (cpu_ms / wall_ms) * 100.0

        self.metrics = {
            "wall_time_ms": round(wall_ms, 3),
            "cpu_time_ms": round(cpu_ms, 3),
            "cpu_ratio_pct": round(cpu_ratio_pct, 2),
            "memory_delta_mb": round(delta_mb, 4),
            "peak_memory_mb": round(peak_mb, 4),
        }
        return dict(self.metrics)

    def __enter__(self) -> ResourceTracker:
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.stop()


def _percentile(sorted_values: list[float], pct: float) -> float:
    """Compute a nearest-rank percentile on a non-empty sorted sequence."""
    if not sorted_values:
        return 0.0
    rank = max(1, math.ceil((pct / 100.0) * len(sorted_values)))
    return round(float(sorted_values[rank - 1]), 3)


class PerformanceAnalyzer:
    """Summarizes profiling snapshots, event-loop lag, blocker alerts, and overhead."""

    def compute_lag_stats(self, lag_samples_ms: list[float]) -> dict[str, Any]:
        """Compute summary statistics and percentiles for event-loop lag samples."""
        if not lag_samples_ms:
            return {
                "count": 0,
                "min_ms": 0.0,
                "avg_ms": 0.0,
                "p50_ms": 0.0,
                "p95_ms": 0.0,
                "p99_ms": 0.0,
                "max_ms": 0.0,
            }

        cleaned = sorted(max(0.0, float(v)) for v in lag_samples_ms)
        avg = sum(cleaned) / len(cleaned)
        return {
            "count": len(cleaned),
            "min_ms": round(cleaned[0], 3),
            "avg_ms": round(avg, 3),
            "p50_ms": _percentile(cleaned, 50.0),
            "p95_ms": _percentile(cleaned, 95.0),
            "p99_ms": _percentile(cleaned, 99.0),
            "max_ms": round(cleaned[-1], 3),
        }

    def measure_overhead(
        self,
        baseline_duration_sec: float,
        profiled_duration_sec: float,
        max_overhead_pct: float = 2.0,
    ) -> dict[str, Any]:
        """Evaluate profiler runtime overhead against the target budget (NFR-01 < 2%)."""
        if baseline_duration_sec <= 0:
            raise ValueError("baseline_duration_sec must be > 0")
        if profiled_duration_sec < 0:
            raise ValueError("profiled_duration_sec must be >= 0")

        overhead_pct = ((profiled_duration_sec - baseline_duration_sec) / baseline_duration_sec) * 100.0
        rounded_pct = round(overhead_pct, 3)
        return {
            "baseline_duration_sec": round(float(baseline_duration_sec), 6),
            "profiled_duration_sec": round(float(profiled_duration_sec), 6),
            "overhead_pct": rounded_pct,
            "budget_pct": float(max_overhead_pct),
            "within_budget": rounded_pct <= max_overhead_pct,
        }

    def summarize_blockers(self, alerts: list[dict[str, Any]]) -> dict[str, Any]:
        """Summarize event-loop blocker alerts by severity and offending coroutine."""
        if not alerts:
            return {
                "total_alerts": 0,
                "critical_count": 0,
                "warning_count": 0,
                "max_duration_ms": 0.0,
                "total_blocked_ms": 0.0,
                "top_offender": None,
            }

        critical = sum(1 for a in alerts if a["severity"] == "critical")
        warning = sum(1 for a in alerts if a["severity"] == "warning")
        durations = [float(a["duration_ms"]) for a in alerts]
        offenders = Counter(a["coroutine"] for a in alerts)

        return {
            "total_alerts": len(alerts),
            "critical_count": critical,
            "warning_count": warning,
            "max_duration_ms": round(max(durations), 3),
            "total_blocked_ms": round(sum(durations), 3),
            "top_offender": offenders.most_common(1)[0][0],
        }

    def analyze(
        self,
        aggregates: list[dict[str, Any]],
        blocker_alerts: list[dict[str, Any]],
        lag_samples_ms: list[float] | None = None,
        overhead_result: dict[str, Any] | None = None,
        resource_metrics: dict[str, float] | None = None,
        top_n: int = 5,
    ) -> dict[str, Any]:
        """Produce a unified performance report across stacks, blockers, lag, and overhead."""
        total_samples = sum(int(item["sample_count"]) for item in aggregates)
        top_hotspots = [
            {
                "stack": item["stack"],
                "sample_count": item["sample_count"],
                "percentage": item["percentage"],
            }
            for item in aggregates[:top_n]
        ]

        report: dict[str, Any] = {
            "total_samples": total_samples,
            "unique_stacks": len(aggregates),
            "top_hotspots": top_hotspots,
            "blocker_summary": self.summarize_blockers(blocker_alerts),
            "loop_lag_ms": self.compute_lag_stats(lag_samples_ms or []),
        }
        if overhead_result is not None:
            report["overhead"] = overhead_result
        if resource_metrics is not None:
            report["resource_metrics"] = resource_metrics
        return report
