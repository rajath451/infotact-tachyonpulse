"""Async stack profiler emitting schema-compliant folded_stack samples."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import os
import threading
from typing import Any

VALID_MODES: frozenset[str] = frozenset({"wall", "cpu", "gil", "exception"})


def utc_now_iso() -> str:
    """Return the current UTC timestamp formatted as ISO 8601 with Z suffix."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _format_frame(filename: str, lineno: int, func_name: str) -> str:
    """Format a Python frame cleanly for folded stack output."""
    short_file = os.path.basename(filename) if filename else "<unknown>"
    return f"{short_file}:{func_name}:{lineno}"


def extract_coro_chain(coro: Any) -> list[str]:
    """Walk an active coroutine/generator await chain from outermost to innermost."""
    frames: list[str] = []
    current = coro
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        code = getattr(current, "cr_code", None) or getattr(current, "gi_code", None)
        frame = getattr(current, "cr_frame", None) or getattr(current, "gi_frame", None)
        if frame is not None:
            frames.append(
                _format_frame(frame.f_code.co_filename, frame.f_lineno, frame.f_code.co_name)
            )
        elif code is not None:
            frames.append(_format_frame(code.co_filename, code.co_firstlineno, code.co_name))
        current = getattr(current, "cr_await", None) or getattr(current, "gi_yieldfrom", None)
    return frames


class AsyncStackProfiler:
    """Collects asyncio task stacks and formats them per docs/schema.json."""

    def __init__(
        self,
        pid: int | None = None,
        mode: str = "wall",
        interval_ms: float = 10.0,
    ) -> None:
        resolved_pid = os.getpid() if pid is None else pid
        if resolved_pid < 1:
            raise ValueError("pid must be >= 1")
        if mode not in VALID_MODES:
            raise ValueError(f"Unsupported profiling mode {mode!r}; expected one of {sorted(VALID_MODES)}")
        if interval_ms <= 0:
            raise ValueError("interval_ms must be > 0")

        self.pid = resolved_pid
        self.mode = mode
        self.interval_ms = float(interval_ms)

    def capture_task_frames(self, task: asyncio.Task[Any]) -> list[str]:
        """Extract stack frames for an asyncio Task ordered outermost to innermost."""
        # Walk cr_await / gi_yieldfrom first to preserve the full coroutine await chain.
        formatted = extract_coro_chain(task.get_coro())

        # Supplement with any synchronous frames returned by task.get_stack() if deeper.
        for frame in task.get_stack():
            label = _format_frame(frame.f_code.co_filename, frame.f_lineno, frame.f_code.co_name)
            if label not in formatted:
                formatted.append(label)

        if not formatted:
            task_name = task.get_name() if hasattr(task, "get_name") else "asyncio.Task"
            formatted = [f"<task>:{task_name}"]
        return formatted

    def build_folded_stack(
        self,
        frames: list[str],
        sample_count: int = 1,
        thread_id: int | None = None,
        timestamp: str | None = None,
    ) -> dict[str, Any]:
        """Build a folded_stack payload matching docs/schema.json."""
        if not frames or any(not isinstance(f, str) or not f for f in frames):
            raise ValueError("frames must be a non-empty list of non-empty strings")
        if sample_count < 1:
            raise ValueError("sample_count must be >= 1")

        record: dict[str, Any] = {
            "type": "folded_stack",
            "timestamp": timestamp or utc_now_iso(),
            "pid": self.pid,
            "mode": self.mode,
            "frames": list(frames),
            "sample_count": int(sample_count),
        }
        if thread_id is not None:
            if thread_id < 0:
                raise ValueError("thread_id must be >= 0")
            record["thread_id"] = int(thread_id)
        return record

    def sample_once(self, loop: asyncio.AbstractEventLoop | None = None) -> list[dict[str, Any]]:
        """Capture one snapshot of all unfinished tasks on the target event loop."""
        target_loop = loop or asyncio.get_running_loop()
        now_ts = utc_now_iso()
        tid = threading.get_ident()
        samples: list[dict[str, Any]] = []

        for task in asyncio.all_tasks(target_loop):
            if task.done():
                continue
            frames = self.capture_task_frames(task)
            samples.append(
                self.build_folded_stack(
                    frames=frames,
                    sample_count=1,
                    thread_id=tid,
                    timestamp=now_ts,
                )
            )
        return samples

    async def profile_for(
        self,
        duration_sec: float,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> list[dict[str, Any]]:
        """Sample active asyncio tasks periodically for duration_sec seconds."""
        if duration_sec <= 0:
            raise ValueError("duration_sec must be > 0")

        target_loop = loop or asyncio.get_running_loop()
        collected: list[dict[str, Any]] = []
        deadline = target_loop.time() + duration_sec
        interval_sec = self.interval_ms / 1000.0

        while target_loop.time() < deadline:
            collected.extend(self.sample_once(target_loop))
            await asyncio.sleep(interval_sec)

        return collected
