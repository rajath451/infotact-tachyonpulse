"""Snapshot processor for aggregating folded stacks and diffing regressions."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from sampler.async_profiler import VALID_MODES, utc_now_iso


def fold_frames(frames: list[str]) -> str:
    """Convert an ordered frame list into a semicolon-delimited folded stack string."""
    if not frames or any(not isinstance(f, str) or not f for f in frames):
        raise ValueError("frames must be a non-empty list of non-empty strings")
    return ";".join(frames)


class SnapshotProcessor:
    """Aggregates folded_stack samples into stack_aggregate records and diffs snapshots."""

    def process_samples(
        self,
        samples: list[dict[str, Any]],
        pid: int | None = None,
        mode: str | None = None,
    ) -> list[dict[str, Any]]:
        """Aggregate raw folded_stack samples into schema-compliant stack_aggregate records."""
        if not samples:
            return []
        if mode is not None and mode not in VALID_MODES:
            raise ValueError(f"Unsupported profiling mode {mode!r}")

        counts: dict[tuple[int, str, str], int] = defaultdict(int)
        total_samples = 0

        for sample in samples:
            sample_pid = pid if pid is not None else int(sample["pid"])
            sample_mode = mode if mode is not None else str(sample["mode"])
            if sample_pid < 1:
                raise ValueError("pid must be >= 1")
            if sample_mode not in VALID_MODES:
                raise ValueError(f"Unsupported profiling mode {sample_mode!r}")

            stack_str = fold_frames(sample["frames"])
            count = int(sample.get("sample_count", 1))
            if count < 1:
                raise ValueError("sample_count must be >= 1")

            counts[(sample_pid, sample_mode, stack_str)] += count
            total_samples += count

        now_ts = utc_now_iso()
        aggregates: list[dict[str, Any]] = []
        for (rec_pid, rec_mode, stack_str), count in counts.items():
            pct = round(min(100.0, max(0.0, (count / total_samples) * 100.0)), 2)
            aggregates.append(
                {
                    "type": "stack_aggregate",
                    "timestamp": now_ts,
                    "pid": rec_pid,
                    "mode": rec_mode,
                    "stack": stack_str,
                    "sample_count": count,
                    "percentage": pct,
                }
            )

        aggregates.sort(key=lambda item: (-item["sample_count"], item["stack"]))
        return aggregates

    def to_websocket_message(self, aggregate: dict[str, Any]) -> dict[str, Any]:
        """Wrap a stack_aggregate dict into a schema-compliant websocketMessage envelope."""
        return {
            "event": "stack_update",
            "timestamp": aggregate["timestamp"],
            "data": aggregate,
        }

    def diff_snapshots(
        self,
        baseline: list[dict[str, Any]],
        target: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Compare baseline (Commit A) vs target (Commit B) stack percentages."""
        base_map = {item["stack"]: float(item["percentage"]) for item in baseline}
        target_map = {item["stack"]: float(item["percentage"]) for item in target}
        all_stacks = set(base_map) | set(target_map)

        diffs: list[dict[str, Any]] = []
        for stack in all_stacks:
            base_pct = base_map.get(stack, 0.0)
            target_pct = target_map.get(stack, 0.0)
            delta = round(target_pct - base_pct, 2)
            if delta > 0:
                status = "regression"
            elif delta < 0:
                status = "improvement"
            else:
                status = "unchanged"

            diffs.append(
                {
                    "stack": stack,
                    "baseline_pct": round(base_pct, 2),
                    "target_pct": round(target_pct, 2),
                    "delta_pct": delta,
                    "status": status,
                }
            )

        diffs.sort(key=lambda item: (-abs(item["delta_pct"]), item["stack"]))
        return diffs
