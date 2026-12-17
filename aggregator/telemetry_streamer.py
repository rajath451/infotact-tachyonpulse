"""Fault-tolerant 2-second async telemetry streamer for WebSocket delivery (FR-06, NFR-03)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import inspect
from typing import Any

from aggregator.profiler_session import ProfilerSession

EmitCallback = Callable[[list[dict[str, Any]]], Awaitable[Any] | Any]
SampleSource = Callable[[ProfilerSession], Awaitable[Any] | Any]


async def _maybe_await(result: Any) -> Any:
    if inspect.isawaitable(result):
        return await result
    return result


class TelemetryStreamer:
    """Streams periodic WindowAggregator batches with resilient error and disconnect handling."""

    def __init__(
        self,
        session: ProfilerSession,
        emit_fn: EmitCallback,
        interval_seconds: float = 2.0,
        sample_source: SampleSource | None = None,
    ) -> None:
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be > 0")

        self.session = session
        self.emit_fn = emit_fn
        self.interval_seconds = float(interval_seconds)
        self.sample_source = sample_source

        self.batches_emitted = 0
        self.errors_caught = 0
        self.last_error: str | None = None
        self._running = False
        self._task: asyncio.Task[None] | None = None

    async def _safe_emit(self, messages: list[dict[str, Any]]) -> bool:
        """Deliver messages to emit_fn without letting transport failures crash the streamer."""
        if not messages:
            return True
        try:
            await _maybe_await(self.emit_fn(messages))
            return True
        except Exception as exc:  # noqa: BLE001 - NFR-03 fault tolerance
            self.errors_caught += 1
            self.last_error = f"emit_error:{type(exc).__name__}:{exc}"
            return False

    async def emit_once(self) -> dict[str, Any]:
        """Collect one tick from sample_source (if set), flush window, and emit messages."""
        if self.sample_source is not None:
            try:
                await _maybe_await(self.sample_source(self.session))
            except Exception as exc:  # noqa: BLE001 - NFR-03 target/source fault tolerance
                self.errors_caught += 1
                self.last_error = f"source_error:{type(exc).__name__}:{exc}"
                err_msg = self.session.window.build_status_message(
                    status="error",
                    message=f"Sampling error: {exc}",
                )
                await self._safe_emit([err_msg])
                return {"messages": [err_msg], "emitted": False}

        flushed = self.session.flush_window(include_status=True, status="running")
        ok = await self._safe_emit(flushed["messages"])
        if ok:
            self.batches_emitted += 1
        return {"messages": flushed["messages"], "emitted": ok}

    async def _stream_loop(self) -> None:
        while self._running:
            await asyncio.sleep(self.interval_seconds)
            if not self._running:
                break
            await self.emit_once()

    async def start(self, track_resources: bool = True) -> None:
        """Start ProfilerSession, emit connected status, and launch periodic stream loop."""
        if self._running:
            return
        self.session.start(track_resources=track_resources)
        self._running = True
        connected_msg = self.session.window.build_status_message(
            status="connected",
            message=f"Streaming telemetry for PID {self.session.pid} ({self.session.mode})",
        )
        await self._safe_emit([connected_msg])
        self._task = asyncio.create_task(
            self._stream_loop(),
            name="tachyonpulse-telemetry-streamer",
        )

    async def stop(self) -> dict[str, Any]:
        """Stop periodic streaming, emit final stopped/disconnected messages, and return report."""
        if not self._running:
            return {
                "batches_emitted": self.batches_emitted,
                "errors_caught": self.errors_caught,
                "last_error": self.last_error,
                "session_result": None,
            }

        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

        session_result = self.session.stop()
        if await self._safe_emit(session_result["messages"]):
            self.batches_emitted += 1
        disconnected_msg = self.session.window.build_status_message(
            status="disconnected",
            message=f"Stopped telemetry stream for PID {self.session.pid}",
        )
        await self._safe_emit([disconnected_msg])

        return {
            "batches_emitted": self.batches_emitted,
            "errors_caught": self.errors_caught,
            "last_error": self.last_error,
            "session_result": session_result,
        }
