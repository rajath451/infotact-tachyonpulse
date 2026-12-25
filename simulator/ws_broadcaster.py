"""2-second async WebSocket broadcaster for aggregated frames and blocker alerts."""

import asyncio
import json
import logging
import os
from pathlib import Path
from typing import Any, Protocol

from jsonschema import Draft202012Validator, FormatChecker, ValidationError

from aggregator.profiler_session import ProfilerSession

logger = logging.getLogger(__name__)

BROADCAST_INTERVAL_SECONDS = 2.0
SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


class ClientHub(Protocol):
    """Protocol for WebSocket connection managers consumed by TelemetryBroadcaster."""

    @property
    def client_count(self) -> int: ...

    async def broadcast_json(self, payload: dict[str, Any]) -> None: ...


def _load_validator() -> Draft202012Validator | None:
    """Load docs/schema.json validator if present."""
    if not SCHEMA_PATH.exists():
        return None
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return Draft202012Validator(schema, format_checker=FormatChecker())


class TelemetryBroadcaster:
    """Runs a 2-second async loop streaming aggregated frames and blocker alerts."""

    def __init__(
        self,
        hub: ClientHub,
        interval_seconds: float = BROADCAST_INTERVAL_SECONDS,
        pid: int | None = None,
        mode: str = "wall",
    ) -> None:
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be > 0")
        self._hub = hub
        self._interval_seconds = float(interval_seconds)
        self._pid = pid if pid and pid >= 1 else max(os.getpid(), 1)
        self._mode = mode

        self._lock = asyncio.Lock()
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._session: ProfilerSession | None = None
        self._pending_external_lines: list[str] = []
        self._validator = _load_validator()

        self.batches_broadcast = 0
        self.rejected_messages = 0

    @property
    def is_running(self) -> bool:
        """Return True if the 2-second broadcast task is active."""
        return self._task is not None and not self._task.done()

    def _filter_valid(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Validate outgoing envelopes against docs/schema.json."""
        if self._validator is None:
            return [m for m in messages if isinstance(m, dict)]

        valid: list[dict[str, Any]] = []
        for msg in messages:
            if not isinstance(msg, dict):
                self.rejected_messages += 1
                continue
            try:
                self._validator.validate(msg)
                valid.append(msg)
            except ValidationError as exc:
                self.rejected_messages += 1
                logger.warning("Broadcaster dropped invalid message: %s", exc.message)
        return valid

    async def ingest_folded_lines(self, lines: list[str]) -> int:
        """Ingest Track A folded-stack lines into the active ProfilerSession."""
        cleaned = [line.strip() for line in lines if line and line.strip()]
        if not cleaned:
            return 0

        session = self._session
        if session is not None:
            return await asyncio.to_thread(session.ingest_folded_lines, cleaned)

        self._pending_external_lines.extend(cleaned)
        return len(cleaned)

    async def notify_target_stopped(self, reason: str = "Target process stopped.") -> None:
        """Emit a schema-valid stopped status message when a target process exits."""
        session = self._session
        if session is not None:
            msg = session.window.build_status_message(status="stopped", message=reason)
        else:
            from datetime import datetime, timezone

            msg = {
                "event": "status",
                "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "data": {"status": "stopped", "message": reason, "pid": self._pid},
            }
        for valid_msg in self._filter_valid([msg]):
            await self._hub.broadcast_json(valid_msg)

    async def broadcast_once(self) -> int:
        """Capture one asyncio snapshot, ingest Track A lines, flush, and broadcast."""
        session = self._session
        if session is None:
            return 0

        try:
            if self._pending_external_lines:
                lines = self._pending_external_lines
                self._pending_external_lines = []
                await asyncio.to_thread(session.ingest_folded_lines, lines)

            loop = asyncio.get_running_loop()
            session.capture_async_snapshot(loop=loop)
            flushed = session.flush_window(include_status=True, status="running")
        except ProcessLookupError as exc:
            logger.warning("Target process stopped during broadcast tick: %s", exc)
            await self.notify_target_stopped(f"Target process stopped: {exc}")
            return 0
        except Exception as exc:  # noqa: BLE001 - keep 2s loop resilient
            logger.warning("Broadcaster tick error (recovered): %s", exc)
            err_msg = session.window.build_status_message(
                status="error",
                message=f"Telemetry tick error: {exc}",
            )
            for valid_msg in self._filter_valid([err_msg]):
                await self._hub.broadcast_json(valid_msg)
            return 0

        valid_messages = self._filter_valid(flushed.get("messages", []))

        sent = 0
        for msg in valid_messages:
            await self._hub.broadcast_json(msg)
            sent += 1

        if sent:
            self.batches_broadcast += 1
        return sent

    async def _broadcast_loop(self) -> None:
        """Periodic 2-second broadcast loop yielding between ticks."""
        try:
            while not self._stop_event.is_set():
                await asyncio.sleep(self._interval_seconds)
                if self._stop_event.is_set() or self._hub.client_count == 0:
                    continue
                await self.broadcast_once()
        except asyncio.CancelledError:
            pass

    async def start(self) -> None:
        """Start the ProfilerSession and 2-second broadcast task if not running."""
        async with self._lock:
            if self.is_running:
                return
            self._stop_event.clear()
            self._session = ProfilerSession(
                pid=self._pid,
                mode=self._mode,
                window_seconds=self._interval_seconds,
            )
            self._session.start(track_resources=False)
            self._task = asyncio.create_task(
                self._broadcast_loop(),
                name="tachyonpulse-ws-broadcaster",
            )
            logger.info("TelemetryBroadcaster started (interval=%.2fs).", self._interval_seconds)

    async def stop(self) -> None:
        """Stop the broadcast loop and ProfilerSession cleanly."""
        async with self._lock:
            task = self._task
            session = self._session
            self._task = None
            self._session = None
            self._stop_event.set()

        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        if session is not None:
            session.stop()
        logger.info("TelemetryBroadcaster stopped.")
