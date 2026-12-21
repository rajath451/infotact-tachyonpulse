"""FastAPI WebSocket /ws/profile endpoint with active client tracking."""

import asyncio
from datetime import datetime, timezone
import logging
import os
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from simulator.ws_broadcaster import TelemetryBroadcaster

logger = logging.getLogger(__name__)


def _utc_timestamp() -> str:
    """Return current UTC ISO 8601 timestamp."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class ProfileConnectionManager:
    """Manages active /ws/profile WebSocket clients and coordinates broadcasting."""

    def __init__(self, interval_seconds: float = 2.0) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()
        self._pid = max(os.getpid(), 1)
        self.broadcaster = TelemetryBroadcaster(
            hub=self,
            interval_seconds=interval_seconds,
            pid=self._pid,
        )

    @property
    def active_connections(self) -> list[WebSocket]:
        """Return a snapshot list of currently connected WebSocket clients."""
        return list(self._clients)

    @property
    def client_count(self) -> int:
        """Return the number of active connected clients."""
        return len(self._clients)

    async def connect(self, websocket: WebSocket) -> None:
        """Accept a WebSocket client, track it, and ensure broadcaster is running."""
        await websocket.accept()
        async with self._lock:
            self._clients.add(websocket)
            first_client = len(self._clients) == 1

        if first_client:
            await self.broadcaster.start()

        try:
            await websocket.send_json(
                {
                    "event": "status",
                    "timestamp": _utc_timestamp(),
                    "data": {
                        "status": "connected",
                        "message": "Connected to TachyonPulse /ws/profile stream.",
                        "pid": self._pid,
                    },
                }
            )
        except Exception:
            await self.disconnect(websocket)
            raise

    async def disconnect(self, websocket: WebSocket) -> None:
        """Remove a client and stop the broadcaster when no clients remain."""
        async with self._lock:
            self._clients.discard(websocket)
            empty = len(self._clients) == 0

        if empty:
            await self.broadcaster.stop()

    async def broadcast_json(self, payload: dict[str, Any]) -> None:
        """Send JSON payload to all active clients, pruning disconnected ones."""
        async with self._lock:
            clients = list(self._clients)

        if not clients:
            return

        broken: list[WebSocket] = []
        for client in clients:
            try:
                await client.send_json(payload)
            except (WebSocketDisconnect, RuntimeError, Exception):
                broken.append(client)

        for client in broken:
            await self.disconnect(client)

    async def shutdown(self) -> None:
        """Stop broadcaster and close all active WebSocket connections cleanly."""
        async with self._lock:
            clients = list(self._clients)
            self._clients.clear()

        await self.broadcaster.stop()
        for client in clients:
            try:
                await client.close(code=1001)
            except Exception:
                pass


profile_manager = ProfileConnectionManager()
router = APIRouter(tags=["WebSocket Profile"])


@router.websocket("/ws/profile")
async def websocket_profile_endpoint(websocket: WebSocket) -> None:
    """Stream 2-second aggregated frames and blocker alerts to connected clients."""
    await profile_manager.connect(websocket)
    try:
        while True:
            await websocket.receive()
    except WebSocketDisconnect:
        pass
    except RuntimeError:
        pass
    finally:
        await profile_manager.disconnect(websocket)
