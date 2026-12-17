"""Mock WebSocket telemetry streaming server for TachyonPulse frontend testing.

Streams ``stack_update`` (``stack_aggregate``) and ``blocker_alert`` payloads
wrapped in the ``websocketMessage`` envelope defined in ``docs/schema.json`` at
a consistent 2-second interval.
"""

import asyncio
from datetime import datetime, timezone
import logging
import os
from typing import Any

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from simulator.telemetry_bridge import live_bridge

logger = logging.getLogger(__name__)

STREAM_INTERVAL_SECONDS = 2.0

_SAMPLE_STACKS: tuple[dict[str, Any], ...] = (
    {
        "mode": "cpu",
        "stack": (
            "uvicorn.main;starlette.routing;"
            "simulator.routes.stress.trigger_cpu_stress;_run_cpu_workload"
        ),
        "sample_count": 48,
        "percentage": 64.0,
    },
    {
        "mode": "wall",
        "stack": (
            "asyncio.runners;asyncio.base_events;"
            "simulator.routes.stress.trigger_memory_stress;asyncio.sleep"
        ),
        "sample_count": 21,
        "percentage": 28.0,
    },
    {
        "mode": "gil",
        "stack": (
            "threading.Thread.run;concurrent.futures.thread;"
            "simulator.routes.stress._run_cpu_workload;hashlib.sha256"
        ),
        "sample_count": 14,
        "percentage": 18.5,
    },
)

_SAMPLE_BLOCKERS: tuple[dict[str, Any], ...] = (
    {
        "duration_ms": 51.8,
        "threshold_ms": 20.0,
        "coroutine": "simulator.routes.blockers.trigger_event_loop_blocker",
        "message": (
            "Synchronous time.sleep(0.05) stalled the asyncio event loop for 51.8ms."
        ),
        "severity": "warning",
    },
    {
        "duration_ms": 142.5,
        "threshold_ms": 20.0,
        "coroutine": "simulator.routes.stress.trigger_memory_stress",
        "message": (
            "Severe event-loop stall detected during synchronous page commit (142.5ms)."
        ),
        "severity": "critical",
    },
)


def _utc_timestamp() -> str:
    """Return the current UTC timestamp in ISO 8601 format."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class MockTelemetryGenerator:
    """Generate schema-compliant mock folded-stack and blocker-alert messages."""

    def __init__(self, pid: int | None = None) -> None:
        """Initialize the generator with a valid positive process ID."""
        self._pid = pid if pid and pid >= 1 else max(os.getpid(), 1)
        self._sequence = 0

    def build_status_message(
        self,
        status_value: str,
        message: str,
    ) -> dict[str, Any]:
        """Build a ``status`` websocketMessage envelope."""
        return {
            "event": "status",
            "timestamp": _utc_timestamp(),
            "data": {
                "status": status_value,
                "message": message,
                "pid": self._pid,
            },
        }

    def next_message(self) -> dict[str, Any]:
        """Return the next alternating stack_update or blocker_alert envelope."""
        step = self._sequence
        self._sequence += 1
        now = _utc_timestamp()

        if step % 3 == 2:
            blocker = _SAMPLE_BLOCKERS[(step // 3) % len(_SAMPLE_BLOCKERS)]
            return {
                "event": "blocker_alert",
                "timestamp": now,
                "data": {
                    "type": "blocker_alert",
                    "timestamp": now,
                    "pid": self._pid,
                    "duration_ms": blocker["duration_ms"],
                    "threshold_ms": blocker["threshold_ms"],
                    "coroutine": blocker["coroutine"],
                    "message": blocker["message"],
                    "severity": blocker["severity"],
                },
            }

        stack_sample = _SAMPLE_STACKS[step % len(_SAMPLE_STACKS)]
        return {
            "event": "stack_update",
            "timestamp": now,
            "data": {
                "type": "stack_aggregate",
                "timestamp": now,
                "pid": self._pid,
                "mode": stack_sample["mode"],
                "stack": stack_sample["stack"],
                "sample_count": stack_sample["sample_count"],
                "percentage": stack_sample["percentage"],
            },
        }


class WebSocketConnectionManager:
    """Manage connected WebSocket clients and periodic telemetry broadcasts."""

    def __init__(self, interval_seconds: float = STREAM_INTERVAL_SECONDS) -> None:
        """Initialize client tracking and streaming configuration."""
        self._interval_seconds = interval_seconds
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()
        self._stop_event = asyncio.Event()
        self._stream_task: asyncio.Task[None] | None = None
        self._generator = MockTelemetryGenerator()

    @property
    def client_count(self) -> int:
        """Return the number of currently connected WebSocket clients."""
        return len(self._clients)

    @property
    def is_streaming(self) -> bool:
        """Return True if the broadcast loop task is currently active."""
        return self._stream_task is not None and not self._stream_task.done()

    async def connect(self, websocket: WebSocket) -> None:
        """Accept a client connection, send status, and ensure streaming is active."""
        await websocket.accept()
        async with self._lock:
            self._clients.add(websocket)
            await self._ensure_stream_started_locked()

        try:
            await websocket.send_json(
                self._generator.build_status_message(
                    "connected",
                    "Connected to TachyonPulse mock telemetry stream.",
                )
            )
        except Exception:
            await self.disconnect(websocket)
            raise

    async def disconnect(self, websocket: WebSocket) -> None:
        """Remove a client and stop the stream loop if no clients remain."""
        async with self._lock:
            self._clients.discard(websocket)
            if not self._clients:
                await self._stop_stream_locked()

    async def broadcast_json(self, payload: dict[str, Any]) -> None:
        """Send a JSON payload to all active clients, cleaning up broken ones."""
        async with self._lock:
            clients = list(self._clients)

        if not clients:
            return

        disconnected: list[WebSocket] = []
        for client in clients:
            try:
                await client.send_json(payload)
            except (WebSocketDisconnect, RuntimeError, Exception):
                disconnected.append(client)

        if disconnected:
            async with self._lock:
                for client in disconnected:
                    self._clients.discard(client)
                if not self._clients:
                    await self._stop_stream_locked()

    async def shutdown(self) -> None:
        """Close active client connections and stop the streaming task cleanly."""
        async with self._lock:
            clients = list(self._clients)
            self._clients.clear()
            await self._stop_stream_locked()

        for client in clients:
            try:
                await client.close(code=1001)
            except Exception:
                pass

    async def _ensure_stream_started_locked(self) -> None:
        """Start the periodic broadcast task if not already running."""
        if self.is_streaming:
            return
        self._stop_event.clear()
        self._stream_task = asyncio.create_task(
            self._stream_loop(),
            name="tachyonpulse-ws-mock-stream",
        )
        logger.info("Mock WebSocket telemetry stream started.")

    async def _stop_stream_locked(self) -> None:
        """Stop and await the periodic broadcast task cleanly."""
        task = self._stream_task
        if task is None:
            return
        self._stop_event.set()
        if not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._stream_task = None
        logger.info("Mock WebSocket telemetry stream stopped.")

    async def _stream_loop(self) -> None:
        """Broadcast mock telemetry every ``_interval_seconds`` while clients exist."""
        try:
            while not self._stop_event.is_set():
                await asyncio.sleep(self._interval_seconds)
                if self._stop_event.is_set():
                    break
                payload = self._generator.next_message()
                await self.broadcast_json(payload)
        except asyncio.CancelledError:
            pass


ws_manager = WebSocketConnectionManager()
router = APIRouter(tags=["WebSocket Telemetry"])


@router.websocket("/ws/mock")
async def websocket_mock_stream(websocket: WebSocket) -> None:
    """Stream mock folded-stack updates and blocker alerts every 2 seconds."""
    await ws_manager.connect(websocket)
    try:
        while True:
            # Keep the connection open and detect client disconnect frames.
            await websocket.receive()
    except WebSocketDisconnect:
        pass
    except RuntimeError:
        pass
    finally:
        await ws_manager.disconnect(websocket)


@router.websocket("/ws/stream")
async def websocket_telemetry_stream(
    websocket: WebSocket,
    mode: str = Query(default="live", pattern="^(live|mock)$"),
) -> None:
    """Stream live ProfilerSession telemetry (default) or mock telemetry (?mode=mock)."""
    manager = ws_manager if mode == "mock" else live_bridge
    await manager.connect(websocket)
    try:
        while True:
            # Keep the connection open and detect client disconnect frames.
            await websocket.receive()
    except WebSocketDisconnect:
        pass
    except RuntimeError:
        pass
    finally:
        await manager.disconnect(websocket)
