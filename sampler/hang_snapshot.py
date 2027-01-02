"""Hung-process one-shot snapshot dumper for health-check timeouts (FR-08)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
import os
from pathlib import Path
import sys
import threading
import traceback
from typing import Any

from sampler.async_profiler import extract_coro_chain, utc_now_iso


def _safe_frames_from_frame(frame: Any) -> list[str]:
    """Extract call frames only (never local vars/secrets per NFR-05)."""
    extracted = traceback.extract_stack(frame)
    return [f"{os.path.basename(item.filename)}:{item.name}:{item.lineno}" for item in extracted]


class HangSnapshotDumper:
    """Captures and persists one-shot thread and coroutine dumps on health-check hangs."""

    def __init__(self, pid: int | None = None) -> None:
        resolved_pid = os.getpid() if pid is None else pid
        if resolved_pid < 1:
            raise ValueError("pid must be >= 1")
        self.pid = resolved_pid

    def capture_thread_stacks(self) -> list[dict[str, Any]]:
        """Capture call stacks across all live OS threads in the process."""
        thread_meta = {t.ident: t for t in threading.enumerate() if t.ident is not None}
        snapshots: list[dict[str, Any]] = []

        for tid, frame in sys._current_frames().items():
            thread_obj = thread_meta.get(tid)
            snapshots.append(
                {
                    "thread_id": tid,
                    "name": thread_obj.name if thread_obj is not None else f"Thread-{tid}",
                    "daemon": bool(thread_obj.daemon) if thread_obj is not None else False,
                    "frames": _safe_frames_from_frame(frame),
                }
            )

        snapshots.sort(key=lambda item: item["thread_id"])
        return snapshots

    def capture_async_tasks(
        self,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> list[dict[str, Any]]:
        """Capture await-chains for all unfinished asyncio tasks on the event loop."""
        target_loop = loop
        if target_loop is None:
            try:
                target_loop = asyncio.get_running_loop()
            except RuntimeError:
                return []

        tasks_out: list[dict[str, Any]] = []
        for task in asyncio.all_tasks(target_loop):
            if task.done():
                continue
            frames = extract_coro_chain(task.get_coro())
            tasks_out.append(
                {
                    "name": task.get_name() if hasattr(task, "get_name") else "asyncio.Task",
                    "cancelled": task.cancelled(),
                    "frames": frames,
                }
            )
        return tasks_out

    def capture_snapshot(
        self,
        reason: str = "health_check_timeout",
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> dict[str, Any]:
        """Create a complete one-shot snapshot of all threads and async coroutines."""
        if not reason:
            raise ValueError("reason must be a non-empty string")

        threads = self.capture_thread_stacks()
        async_tasks = self.capture_async_tasks(loop=loop)
        return {
            "type": "hang_snapshot",
            "timestamp": utc_now_iso(),
            "pid": self.pid,
            "reason": reason,
            "thread_count": len(threads),
            "async_task_count": len(async_tasks),
            "threads": threads,
            "async_tasks": async_tasks,
        }

    def save_snapshot(
        self,
        snapshot: dict[str, Any],
        output_dir: str | Path,
    ) -> Path:
        """Persist a captured hang snapshot as JSON inside output_dir."""
        import json

        target_dir = Path(output_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
        out_path = target_dir / f"hang_{snapshot['pid']}_{stamp}.json"
        out_path.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
        return out_path

    async def check_health_and_capture(
        self,
        probe_fn: Callable[[], Awaitable[Any]],
        timeout_sec: float = 1.0,
        output_dir: str | Path | None = None,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> dict[str, Any]:
        """Run an async health check; capture a one-shot dump if it times out or fails."""
        if timeout_sec <= 0:
            raise ValueError("timeout_sec must be > 0")

        target_loop = loop or asyncio.get_running_loop()
        probe_task = target_loop.create_task(
            probe_fn(),
            name="tachyonpulse-health-probe",
        )
        # A frozen loop cannot time itself out, so a separate thread watches the clock.
        finished = threading.Event()
        frozen: list[dict[str, Any]] = []

        def _watch_for_freeze() -> None:
            if not finished.wait(timeout_sec + 0.1):
                frozen.append(
                    self.capture_snapshot(
                        reason=f"event_loop_blocked_over_{timeout_sec}s", loop=target_loop
                    )
                )

        watchdog = threading.Thread(target=_watch_for_freeze, daemon=True)
        watchdog.start()
        try:
            done, _pending = await asyncio.wait({probe_task}, timeout=timeout_sec)
        finally:
            finished.set()
            watchdog.join()

        if frozen:
            snapshot = frozen[0]
            reason = snapshot["reason"]
            probe_task.cancel()
            await asyncio.gather(probe_task, return_exceptions=True)
        elif probe_task in done:
            exc = probe_task.exception()
            if exc is None:
                return {"healthy": True, "reason": None, "snapshot": None, "saved_path": None}
            reason = f"health_check_error:{type(exc).__name__}"
            snapshot = self.capture_snapshot(reason=reason, loop=target_loop)
        else:
            # Capture snapshot BEFORE cancelling the timed-out probe so its stack is preserved.
            reason = f"health_check_timeout_after_{timeout_sec}s"
            snapshot = self.capture_snapshot(reason=reason, loop=target_loop)
            probe_task.cancel()
            try:
                await probe_task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

        saved_path = (
            str(self.save_snapshot(snapshot, output_dir))
            if output_dir is not None
            else None
        )
        return {
            "healthy": False,
            "reason": reason,
            "snapshot": snapshot,
            "saved_path": saved_path,
        }
