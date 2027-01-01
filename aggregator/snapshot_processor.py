"""Snapshot processor for aggregating folded stacks and diffing regressions."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from sampler.async_profiler import VALID_MODES, utc_now_iso


def fold_frames(frames: list[str]) -> str:
    """Convert an ordered frame list into a semicolon-delimited folded stack string."""
    if not frames or any(not isinstance(f, str) or not f for f in frames):
        raise ValueError("frames must be a non-empty list of non-empty strings")
    return ";".join(frames)


class SnapshotProcessor:
    """Aggregates folded_stack samples into stack_aggregate records and diffs snapshots."""

    def parse_folded_lines(
        self,
        lines: str | Iterable[str],
        pid: int,
        mode: str = "wall",
        timestamp: str | None = None,
    ) -> list[dict[str, Any]]:
        """Parse semicolon-delimited folded stack text lines into folded_stack records."""
        if pid < 1:
            raise ValueError("pid must be >= 1")
        if mode not in VALID_MODES:
            raise ValueError(f"Unsupported profiling mode {mode!r}")

        raw_lines = lines.splitlines() if isinstance(lines, str) else lines
        now_ts = timestamp or utc_now_iso()
        parsed: list[dict[str, Any]] = []

        for raw in raw_lines:
            text = raw.strip()
            if not text or text.startswith("#"):
                continue

            parts = text.rsplit(maxsplit=1)
            if len(parts) != 2:
                raise ValueError(f"Invalid folded stack line (expected '<stack> <count>'): {raw!r}")

            stack_str, count_str = parts
            try:
                count = int(count_str)
            except ValueError as exc:
                raise ValueError(f"Invalid sample count in folded line {raw!r}") from exc
            if count < 1:
                raise ValueError("sample_count must be >= 1")

            frames = [f.strip() for f in stack_str.split(";") if f.strip()]
            if not frames:
                raise ValueError(f"No stack frames found in folded line {raw!r}")

            thread_id: int | None = None
            if len(frames) > 1 and frames[0].startswith("tid:") and frames[0][4:].isdigit():
                thread_id = int(frames[0][4:])
                frames = frames[1:]

            record: dict[str, Any] = {
                "type": "folded_stack",
                "timestamp": now_ts,
                "pid": int(pid),
                "mode": mode,
                "frames": frames,
                "sample_count": count,
            }
            if thread_id is not None:
                record["thread_id"] = thread_id
            parsed.append(record)
        return parsed

    def filter_by_mode(
        self,
        records: Iterable[dict[str, Any]],
        mode: str,
    ) -> list[dict[str, Any]]:
        """Return only records matching the requested profiling mode."""
        if mode not in VALID_MODES:
            raise ValueError(f"Unsupported profiling mode {mode!r}")
        return [item for item in records if item.get("mode") == mode]

    def summarize_threads(
        self,
        samples: Iterable[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Summarize sample counts and percentage shares grouped by thread_id."""
        counts: dict[str, int] = defaultdict(int)
        total = 0
        for sample in samples:
            tid = sample.get("thread_id")
            key = str(tid) if tid is not None else "unknown"
            cnt = int(sample.get("sample_count", 1))
            if cnt < 1:
                raise ValueError("sample_count must be >= 1")
            counts[key] += cnt
            total += cnt

        if total == 0:
            return []

        summary = [
            {
                "thread_id": int(k) if k.isdigit() else k,
                "sample_count": cnt,
                "percentage": round((cnt / total) * 100.0, 2),
            }
            for k, cnt in counts.items()
        ]
        summary.sort(key=lambda item: (-item["sample_count"], str(item["thread_id"])))
        return summary

    def process_folded_lines(
        self,
        lines: str | Iterable[str],
        pid: int,
        mode: str = "wall",
    ) -> list[dict[str, Any]]:
        """Parse raw folded lines and aggregate them directly into stack_aggregate records."""
        samples = self.parse_folded_lines(lines=lines, pid=pid, mode=mode)
        return self.process_samples(samples)

    def build_batch_messages(
        self,
        aggregates: list[dict[str, Any]],
        alerts: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        """Build schema-compliant websocketMessage envelopes for a streaming batch."""
        messages = [self.to_websocket_message(agg) for agg in aggregates]
        for alert in alerts or []:
            messages.append(
                {
                    "event": "blocker_alert",
                    "timestamp": alert["timestamp"],
                    "data": alert,
                }
            )
        return messages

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
        """Compare baseline (Commit A) vs target (Commit B) stack percentages matching Rust diff_engine."""
        import math

        def _round_two(value: float) -> float:
            rounded = math.copysign(math.floor(abs(value) * 100.0 + 0.5) / 100.0, value)
            return 0.0 if rounded == 0.0 else rounded

        def _normalized_map(items: list[dict[str, Any]]) -> dict[str, float]:
            total_samples = sum(int(item.get("sample_count", 0)) for item in items)
            out: dict[str, float] = {}
            if total_samples > 0:
                for item in items:
                    stack = str(item["stack"])
                    out[stack] = out.get(stack, 0.0) + (int(item.get("sample_count", 0)) / total_samples) * 100.0
            else:
                for item in items:
                    stack = str(item["stack"])
                    pct = float(item.get("percentage", 0.0))
                    safe_pct = max(0.0, min(100.0, pct)) if math.isfinite(pct) else 0.0
                    out[stack] = out.get(stack, 0.0) + safe_pct
            return out

        base_map = _normalized_map(baseline)
        target_map = _normalized_map(target)
        all_stacks = set(base_map) | set(target_map)

        diffs: list[dict[str, Any]] = []
        for stack in all_stacks:
            b_raw = base_map.get(stack, 0.0)
            t_raw = target_map.get(stack, 0.0)
            base_pct = _round_two(b_raw)
            target_pct = _round_two(t_raw)
            delta = _round_two(t_raw - b_raw)
            if delta > 0:
                status = "regression"
            elif delta < 0:
                status = "improvement"
            else:
                status = "unchanged"

            diffs.append(
                {
                    "stack": stack,
                    "baseline_pct": base_pct,
                    "target_pct": target_pct,
                    "delta_pct": delta,
                    "status": status,
                }
            )

        diffs.sort(key=lambda item: (-abs(item["delta_pct"]), item["stack"]))
        return diffs
