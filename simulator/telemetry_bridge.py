"""Live telemetry bridge connecting ProfilerSession and TelemetryStreamer to FastAPI WebSockets.

Distinction between telemetry sources:
    1. **In-process asyncio snapshots** (``capture_async_snapshot``):
       Inspects unfinished ``asyncio`` tasks on the FastAPI event loop. This
       provides live coroutine stack visibility for the simulator process, NOT
       system-wide OS thread or native C-frame PID profiling.
    2. **External sampler ingestion** (``ingest_folded_lines`` / ``POST /telemetry/ingest``):
       Accepts folded-stack lines (``frame_a;frame_b 12``) produced by an
       external PID/thread sampler (such as ``sampler.attacher``) and forwards
       them through ``ProfilerSession`` into the 2-second WebSocket stream.
"""

import asyncio
from collections import deque
import json
import logging
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect, status
from jsonschema import Draft202012Validator, FormatChecker, ValidationError
from pydantic import BaseModel, Field, field_validator, model_validator

from aggregator.profiler_session import ProfilerSession
from aggregator.security_guard import sanitize_text
from aggregator.telemetry_streamer import TelemetryStreamer
from sampler.formatter import parse_folded_line
from sampler.serializer import decode_batch

logger = logging.getLogger(__name__)

LIVE_STREAM_INTERVAL_SECONDS = 2.0
SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


def clean_folded_line(line: str) -> str | None:
    """Return a safe 'stack count' line, or None when the line is not valid."""
    parts = line.rsplit(maxsplit=1)
    if len(parts) != 2 or not parts[1].isdecimal() or int(parts[1]) < 1:
        return None
    stack = ";".join(f.strip() for f in parts[0].split(";") if f.strip())
    return f"{sanitize_text(stack)} {int(parts[1])}" if stack else None


def _load_schema_validator() -> Draft202012Validator | None:
    """Load the shared telemetry JSON Schema validator if available."""
    if not SCHEMA_PATH.exists():
        logger.warning("Shared schema not found at %s; schema validation disabled.", SCHEMA_PATH)
        return None
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return Draft202012Validator(schema, format_checker=FormatChecker())


def batches_to_folded_lines(batches: list[str | dict[str, Any]]) -> list[str]:
    """Convert serialized sampler NDJSON batches (or dicts) to folded-stack lines."""
    lines: list[str] = []
    for raw in batches:
        if isinstance(raw, str):
            stripped = raw.strip()
            if not stripped:
                continue
            parsed = json.loads(stripped)
            if isinstance(parsed, dict) and parsed.get("type") in ("window_end", "stream_end"):
                continue
            batch = decode_batch(stripped)
        elif isinstance(raw, dict):
            if raw.get("type") in ("window_end", "stream_end"):
                continue
            if raw.get("type") != "batch" or "samples" not in raw:
                raise ValueError("Not a valid batch dict")
            batch = raw
        else:
            raise ValueError(f"Unsupported batch entry type: {type(raw).__name__}")

        for stack, count in batch["samples"]:
            lines.append(f"{stack} {int(count)}")
    return lines


class ExternalFoldedIngestRequest(BaseModel):
    """Request payload for ingesting external PID/thread folded-stack lines or batches."""

    lines: list[str] = Field(
        default_factory=list,
        max_length=5000,
        description="Folded-stack lines in 'frame_a;frame_b;frame_c 12' format.",
    )
    batches: list[str | dict[str, Any]] = Field(
        default_factory=list,
        max_length=500,
        description="Serialized sampler NDJSON batch strings or batch dicts.",
    )

    @field_validator("lines")
    @classmethod
    def _validate_folded_lines(cls, value: list[str]) -> list[str]:
        for idx, line in enumerate(value):
            if not isinstance(line, str) or parse_folded_line(line) is None:
                raise ValueError(
                    f"Invalid folded-stack line at index {idx}: expected 'frame_a;frame_b <positive_int>'."
                )
        return value

    @model_validator(mode="after")
    def _require_lines_or_batches(self) -> "ExternalFoldedIngestRequest":
        if not self.lines and not self.batches:
            raise ValueError("Provide at least one item in 'lines' or 'batches'.")
        return self

    @field_validator("lines")
    @classmethod
    def _validate_lines(cls, value: list[str]) -> list[str]:
        for idx, line in enumerate(value):
            if line.strip() and clean_folded_line(line) is None:
                raise ValueError(f"Invalid folded-stack line at index {idx}")
        return value


class ExternalFoldedIngestResponse(BaseModel):
    """Response payload confirming external folded-stack ingestion."""

    status: str
    accepted_records: int
    streaming_active: bool
    source: str


class LiveTelemetryBridge:
    """Bridges ProfilerSession and TelemetryStreamer to connected FastAPI WebSocket clients."""

    def __init__(
        self,
        interval_seconds: float = LIVE_STREAM_INTERVAL_SECONDS,
        pid: int | None = None,
        mode: str = "wall",
        enable_async_snapshots: bool = True,
    ) -> None:
        """Initialize the bridge without starting background tasks until a client connects."""
        self._interval_seconds = float(interval_seconds)
        self._pid = pid if pid and pid >= 1 else max(os.getpid(), 1)
        self._mode = mode
        self._enable_async_snapshots = enable_async_snapshots

        self._clients: set[WebSocket] = set()
        self._lifecycle_lock = asyncio.Lock()
        self._tick_lock = asyncio.Lock()

        self._session: ProfilerSession | None = None
        self._streamer: TelemetryStreamer | None = None
        self._pending_external_lines: deque[str] = deque(maxlen=50_000)
        self._broadcasters: list[Any] = []
        self._validator = _load_schema_validator()

        self.rejected_messages = 0

    @property
    def client_count(self) -> int:
        """Return the number of currently connected live WebSocket clients."""
        return len(self._clients)

    @property
    def is_streaming(self) -> bool:
        """Return True if a live TelemetryStreamer session is currently active."""
        return (
            self._streamer is not None
            and self._streamer._running
            and self._streamer._task is not None
            and not self._streamer._task.done()
        )

    def _validate_messages(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Filter out any malformed envelopes that fail docs/schema.json validation."""
        if self._validator is None:
            return [msg for msg in messages if isinstance(msg, dict)]

        valid: list[dict[str, Any]] = []
        for msg in messages:
            if not isinstance(msg, dict):
                self.rejected_messages += 1
                logger.warning("Dropping non-dict telemetry message: %r", type(msg).__name__)
                continue
            try:
                self._validator.validate(msg)
                valid.append(msg)
            except ValidationError as exc:
                self.rejected_messages += 1
                logger.warning("Dropping schema-invalid telemetry message: %s", exc.message)
        return valid

    async def _sample_tick(self, session: ProfilerSession) -> None:
        """Collect one non-overlapping telemetry tick without blocking the event loop."""
        if self._tick_lock.locked():
            return

        async with self._tick_lock:
            try:
                if self._enable_async_snapshots:
                    loop = asyncio.get_running_loop()
                    session.capture_async_snapshot(loop=loop)

                if self._pending_external_lines:
                    lines = list(self._pending_external_lines)
                    self._pending_external_lines.clear()
                    # Offload large external folded-line parsing to a worker thread.
                    await asyncio.to_thread(session.ingest_folded_lines, lines)
            except ProcessLookupError as exc:
                logger.warning("Target process stopped during live tick: %s", exc)
                stopped_msg = session.window.build_status_message(
                    status="stopped",
                    message=f"Target process stopped: {exc}",
                )
                await self._on_batch([stopped_msg])

    async def _on_batch(self, messages: list[dict[str, Any]]) -> None:
        """Validate and broadcast a batch of telemetry messages to all live clients."""
        valid_messages = self._validate_messages(messages)
        if not valid_messages:
            return

        for msg in valid_messages:
            await self.broadcast_json(msg)

    def register_broadcaster(self, broadcaster: Any) -> None:
        """Register a downstream TelemetryBroadcaster to receive ingested Track A lines."""
        if broadcaster not in self._broadcasters:
            self._broadcasters.append(broadcaster)

    async def ingest_external_lines(self, lines: list[str]) -> int:
        """Queue folded-stack lines from an external PID/thread sampler for streaming."""
        cleaned = [c for line in lines if (c := clean_folded_line(line))]
        if not cleaned:
            return 0

        for broadcaster in self._broadcasters:
            await broadcaster.ingest_folded_lines(cleaned)

        async with self._lifecycle_lock:
            session = self._session

        if session is not None:
            return await asyncio.to_thread(session.ingest_folded_lines, cleaned)

        self._pending_external_lines.extend(cleaned)
        return len(cleaned)

    async def connect(self, websocket: WebSocket) -> None:
        """Accept a live WebSocket client and start TelemetryStreamer if this is the first."""
        await websocket.accept()
        streamer_to_start: TelemetryStreamer | None = None
        session_for_status: ProfilerSession | None = None

        async with self._lifecycle_lock:
            self._clients.add(websocket)
            if self._streamer is None:
                self._session = ProfilerSession(
                    pid=self._pid,
                    mode=self._mode,
                    window_seconds=self._interval_seconds,
                )
                self._streamer = TelemetryStreamer(
                    session=self._session,
                    emit_fn=self._on_batch,
                    interval_seconds=self._interval_seconds,
                    sample_source=self._sample_tick,
                )
                streamer_to_start = self._streamer
            else:
                session_for_status = self._session

        # Start outside _lifecycle_lock because TelemetryStreamer.start() awaits
        # emit_fn() immediately, which calls broadcast_json() and acquires _lifecycle_lock.
        if streamer_to_start is not None:
            await streamer_to_start.start(track_resources=False)
            logger.info(
                "Live TelemetryStreamer started (pid=%s, mode=%s, source=asyncio_snapshots+external_ingest).",
                self._pid,
                self._mode,
            )
            return

        # Additional client joining an already-running stream gets an immediate status frame.
        if session_for_status is not None:
            status_msg = session_for_status.window.build_status_message(
                status="connected",
                message=(
                    f"Connected to live telemetry stream for PID {self._pid} "
                    f"({self._mode}; asyncio snapshots + external ingest)"
                ),
            )
            valid = self._validate_messages([status_msg])
            if valid:
                try:
                    await websocket.send_json(valid[0])
                except Exception:
                    await self.disconnect(websocket)
                    raise

    async def disconnect(self, websocket: WebSocket) -> None:
        """Remove a client and stop TelemetryStreamer cleanly when the last client leaves."""
        streamer_to_stop: TelemetryStreamer | None = None
        async with self._lifecycle_lock:
            self._clients.discard(websocket)
            if not self._clients and self._streamer is not None:
                streamer_to_stop = self._streamer
                self._streamer = None
                self._session = None

        if streamer_to_stop is not None:
            await streamer_to_stop.stop()
            logger.info("Live TelemetryStreamer stopped (no remaining clients).")

    async def broadcast_json(self, payload: dict[str, Any]) -> None:
        """Send a validated JSON envelope to all live clients, pruning disconnected ones."""
        async with self._lifecycle_lock:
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
            for client in disconnected:
                await self.disconnect(client)

    async def shutdown(self) -> None:
        """Stop TelemetryStreamer and close all active live WebSocket connections."""
        async with self._lifecycle_lock:
            clients = list(self._clients)
            self._clients.clear()
            streamer = self._streamer
            self._streamer = None
            self._session = None

        if streamer is not None:
            await streamer.stop()

        for client in clients:
            try:
                await client.close(code=1001)
            except Exception:
                pass


live_bridge = LiveTelemetryBridge()
router = APIRouter(prefix="/telemetry", tags=["Live Telemetry"])


@router.post(
    "/ingest",
    response_model=ExternalFoldedIngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def ingest_external_folded_stacks(
    payload: ExternalFoldedIngestRequest,
) -> ExternalFoldedIngestResponse:
    """Ingest folded-stack lines or serialized sampler batches into the live stream."""
    folded_lines = list(payload.lines)
    if payload.batches:
        try:
            folded_lines.extend(batches_to_folded_lines(payload.batches))
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid sampler batch payload: {exc}",
            ) from exc

    accepted = await live_bridge.ingest_external_lines(folded_lines)
    return ExternalFoldedIngestResponse(
        status="accepted",
        accepted_records=accepted,
        streaming_active=live_bridge.is_streaming,
        source="external_sampler_ingest",
    )
