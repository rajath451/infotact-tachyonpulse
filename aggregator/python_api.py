"""High-level Python wrappers for the Rust/PyO3 diff engine and large-dataset benchmarks."""

from __future__ import annotations

import argparse
from collections.abc import Iterable
import json
import os
import statistics
import time
from typing import Any

from aggregator.snapshot_processor import SnapshotProcessor
from sampler.async_profiler import VALID_MODES

try:
    import tachyonpulse_aggregator as rust_agg
except ImportError:  # pragma: no cover - used when compiled extension is not installed
    rust_agg = None


def is_rust_available() -> bool:
    """Return True when the compiled Rust PyO3 extension is importable."""
    return rust_agg is not None


def _coerce_batches(folded: str | Iterable[str]) -> list[str]:
    """Normalize string or iterable folded-stack inputs into a batched string list."""
    if isinstance(folded, str):
        return [folded] if folded.strip() else []
    return [str(item) for item in folded if isinstance(item, str) and item.strip()]


def _summarize_python_diffs(
    base_raw: list[dict[str, Any]],
    target_raw: list[dict[str, Any]],
    diffs: list[dict[str, Any]],
    min_abs_delta_pct: float,
) -> dict[str, Any]:
    filtered = (
        [item for item in diffs if abs(float(item["delta_pct"])) >= min_abs_delta_pct]
        if min_abs_delta_pct > 0.0
        else diffs
    )
    regressions = [d for d in filtered if d["status"] == "regression"]
    improvements = [d for d in filtered if d["status"] == "improvement"]
    unchanged = [d for d in filtered if d["status"] == "unchanged"]

    return {
        "diffs": filtered,
        "baseline_total_samples": sum(int(item["sample_count"]) for item in base_raw),
        "target_total_samples": sum(int(item["sample_count"]) for item in target_raw),
        "regression_count": len(regressions),
        "improvement_count": len(improvements),
        "unchanged_count": len(unchanged),
        "max_regression_pct": round(max((float(d["delta_pct"]) for d in regressions), default=0.0), 2),
        "max_improvement_pct": round(
            max((-float(d["delta_pct"]) for d in improvements), default=0.0), 2
        ),
    }


def aggregate_stacks(
    folded: str | Iterable[str],
    pid: int | None = None,
    mode: str = "wall",
    use_rust: bool = True,
) -> list[dict[str, Any]]:
    """Aggregate folded stack lines or batches using Rust (`tachyonpulse_aggregator`) or Python."""
    resolved_pid = os.getpid() if pid is None else int(pid)
    if resolved_pid < 1:
        raise ValueError("pid must be >= 1")
    if mode not in VALID_MODES:
        raise ValueError(f"Unsupported profiling mode {mode!r}; expected one of {sorted(VALID_MODES)}")

    batches = _coerce_batches(folded)
    if not batches:
        return []

    if use_rust and rust_agg is not None:
        return list(rust_agg.aggregate_folded_batch(batches, pid=resolved_pid, mode=mode))

    processor = SnapshotProcessor()
    return processor.process_folded_lines("\n".join(batches), pid=resolved_pid, mode=mode)


def diff_stacks(
    baseline: str | Iterable[str],
    target: str | Iterable[str],
    min_abs_delta_pct: float = 0.0,
    use_rust: bool = True,
) -> dict[str, Any]:
    """Compare normalized Commit A (`baseline`) vs Commit B (`target`) folded stacks (`FR-05`)."""
    if min_abs_delta_pct < 0.0:
        raise ValueError("min_abs_delta_pct must be >= 0")

    base_batches = _coerce_batches(baseline)
    target_batches = _coerce_batches(target)

    if use_rust and rust_agg is not None:
        summary = dict(
            rust_agg.diff_folded_trees(
                base_batches,
                target_batches,
                min_abs_delta_pct=float(min_abs_delta_pct),
            )
        )
        summary["backend"] = "rust"
        return summary

    processor = SnapshotProcessor()
    base_raw = processor.process_folded_lines("\n".join(base_batches), pid=1, mode="wall") if base_batches else []
    target_raw = (
        processor.process_folded_lines("\n".join(target_batches), pid=1, mode="wall")
        if target_batches
        else []
    )
    diffs = processor.diff_snapshots(base_raw, target_raw)
    summary = _summarize_python_diffs(base_raw, target_raw, diffs, float(min_abs_delta_pct))
    summary["backend"] = "python"
    return summary


def format_diff_report(diff_result: dict[str, Any], top_n: int = 10) -> dict[str, Any]:
    """Extract top regressions and improvements from `diff_stacks` output for CLI/UI display."""
    if top_n < 1:
        raise ValueError("top_n must be >= 1")
    diffs = list(diff_result.get("diffs", []))
    regressions = sorted(
        (d for d in diffs if d.get("status") == "regression"),
        key=lambda d: (-float(d["delta_pct"]), str(d["stack"])),
    )[:top_n]
    improvements = sorted(
        (d for d in diffs if d.get("status") == "improvement"),
        key=lambda d: (float(d["delta_pct"]), str(d["stack"])),
    )[:top_n]

    return {
        "backend": diff_result.get("backend", "unknown"),
        "baseline_total_samples": int(diff_result.get("baseline_total_samples", 0)),
        "target_total_samples": int(diff_result.get("target_total_samples", 0)),
        "regression_count": int(diff_result.get("regression_count", len(regressions))),
        "improvement_count": int(diff_result.get("improvement_count", len(improvements))),
        "unchanged_count": int(diff_result.get("unchanged_count", 0)),
        "max_regression_pct": float(diff_result.get("max_regression_pct", 0.0)),
        "max_improvement_pct": float(diff_result.get("max_improvement_pct", 0.0)),
        "top_regressions": regressions,
        "top_improvements": improvements,
    }


def _generate_benchmark_datasets(line_count: int) -> tuple[list[str], list[str]]:
    """Build deterministic Commit A (baseline) and Commit B (target) folded batches."""
    baseline = [
        f"tid:{idx % 4};uvicorn.run;fastapi.app;route_{idx % 25};handler {(idx % 3) + 1}"
        for idx in range(line_count)
    ]
    # Shift weight toward route_0..route_4 to exercise real +%/−% normalization in diff benchmark.
    target = [
        f"tid:{idx % 4};uvicorn.run;fastapi.app;route_{idx % 25};handler "
        f"{((idx % 3) + 4) if (idx % 25) < 5 else ((idx % 3) + 1)}"
        for idx in range(line_count)
    ]
    return baseline, target


def benchmark_large_dataset(
    line_count: int = 100_000,
    rounds: int = 5,
    compare_python: bool = True,
    pid: int = 4242,
    mode: str = "wall",
) -> dict[str, Any]:
    """Benchmark Rust aggregation and normalized tree diff latency on large folded datasets."""
    if line_count < 1:
        raise ValueError("line_count must be >= 1")
    if rounds < 1:
        raise ValueError("rounds must be >= 1")
    if pid < 1:
        raise ValueError("pid must be >= 1")
    if mode not in VALID_MODES:
        raise ValueError(f"Unsupported profiling mode {mode!r}")

    baseline_batch, target_batch = _generate_benchmark_datasets(line_count)

    report: dict[str, Any] = {
        "line_count": line_count,
        "rounds": rounds,
        "rust_available": is_rust_available(),
    }

    if rust_agg is not None:
        # Warmup pass so one-time initialization does not skew median latency.
        _ = rust_agg.aggregate_folded_batch(baseline_batch[:1000], pid=pid, mode=mode)
        _ = rust_agg.diff_folded_trees(baseline_batch[:1000], target_batch[:1000])

        agg_times_ms: list[float] = []
        diff_times_ms: list[float] = []
        last_agg_count = 0
        last_diff_summary: dict[str, Any] = {}

        for _ in range(rounds):
            t0 = time.perf_counter()
            aggs = rust_agg.aggregate_folded_batch(baseline_batch, pid=pid, mode=mode)
            agg_times_ms.append((time.perf_counter() - t0) * 1000.0)
            last_agg_count = len(aggs)

            t1 = time.perf_counter()
            last_diff_summary = rust_agg.diff_folded_trees(baseline_batch, target_batch)
            diff_times_ms.append((time.perf_counter() - t1) * 1000.0)

        rust_agg_med_ms = round(statistics.median(agg_times_ms), 3)
        rust_diff_med_ms = round(statistics.median(diff_times_ms), 3)
        report.update(
            {
                "unique_stacks": last_agg_count,
                "rust_agg_median_ms": rust_agg_med_ms,
                "rust_agg_min_ms": round(min(agg_times_ms), 3),
                "rust_agg_lines_per_sec": round(line_count / (rust_agg_med_ms / 1000.0), 1),
                "rust_diff_median_ms": rust_diff_med_ms,
                "rust_diff_min_ms": round(min(diff_times_ms), 3),
                "diff_regressions": int(last_diff_summary.get("regression_count", 0)),
                "diff_improvements": int(last_diff_summary.get("improvement_count", 0)),
                "max_regression_pct": float(last_diff_summary.get("max_regression_pct", 0.0)),
            }
        )

    if compare_python:
        processor = SnapshotProcessor()
        py_times_ms: list[float] = []
        for _ in range(rounds):
            t0 = time.perf_counter()
            py_aggs = processor.process_folded_lines(baseline_batch, pid=pid, mode=mode)
            py_times_ms.append((time.perf_counter() - t0) * 1000.0)
            report.setdefault("unique_stacks", len(py_aggs))

        py_med_ms = round(statistics.median(py_times_ms), 3)
        report["python_agg_median_ms"] = py_med_ms
        report["python_agg_lines_per_sec"] = round(line_count / (py_med_ms / 1000.0), 1)
        if "rust_agg_median_ms" in report and report["rust_agg_median_ms"] > 0:
            report["rust_speedup_x"] = round(py_med_ms / float(report["rust_agg_median_ms"]), 2)

    return report


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run TachyonPulse Rust/PyO3 aggregation and diff latency benchmarks."
    )
    parser.add_argument("--lines", type=int, default=100_000, help="Folded stack lines per run")
    parser.add_argument("--rounds", type=int, default=5, help="Timed benchmark rounds")
    parser.add_argument(
        "--skip-python",
        action="store_true",
        help="Skip pure-Python SnapshotProcessor baseline comparison",
    )
    return parser


def main() -> None:
    args = _build_arg_parser().parse_args()
    result = benchmark_large_dataset(
        line_count=args.lines,
        rounds=args.rounds,
        compare_python=not args.skip_python,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
