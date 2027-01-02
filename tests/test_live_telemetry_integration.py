"""Day 9 integration tests for LiveTelemetryBridge, ProfilerSession, and WebSocket routes."""

import asyncio
import json
from pathlib import Path
import time
from typing import Any
import unittest

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker

from sampler.formatter import to_folded_text, to_records
from sampler.serializer import encode_batches
from simulator.main import app
from simulator.telemetry_bridge import (
    ExternalFoldedIngestRequest,
    LiveTelemetryBridge,
    batches_to_folded_lines,
    ingest_external_folded_stacks,
)

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


class _FakeWebSocket:
    """Minimal async WebSocket test double for LiveTelemetryBridge tests."""

    def __init__(self, fail_on_send: bool = False) -> None:
        self.accepted = False
        self.closed = False
        self.fail_on_send = fail_on_send
        self.sent_messages: list[dict[str, Any]] = []

    async def accept(self) -> None:
        self.accepted = True

    async def send_json(self, data: dict[str, Any]) -> None:
        if self.fail_on_send:
            raise RuntimeError("Simulated client disconnect")
        self.sent_messages.append(data)

    async def close(self, code: int = 1000) -> None:
        self.closed = True


class LiveTelemetryIntegrationTests(unittest.IsolatedAsyncioTestCase):
    """Verify end-to-end live telemetry forwarding, schema compliance, and lifecycle."""

    @classmethod
    def setUpClass(cls) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.validator = Draft202012Validator(schema, format_checker=FormatChecker())

    def test_live_and_mock_routes_registered(self) -> None:
        """Confirm /ws/stream, /ws/mock, and /telemetry/ingest work via TestClient."""
        with TestClient(app) as client:
            self.assertEqual(client.get("/health").status_code, 200)
            with client.websocket_connect("/ws/mock") as ws_mock:
                self.assertEqual(ws_mock.receive_json()["event"], "status")
            with client.websocket_connect("/ws/stream?mode=live") as ws_live:
                self.assertEqual(ws_live.receive_json()["event"], "status")

            records = to_records(["uvicorn.main;worker 4"])
            batches = list(encode_batches(records, pid=123))
            resp = client.post("/telemetry/ingest", json={"batches": batches})
            self.assertEqual(resp.status_code, 202)
            self.assertEqual(resp.json()["accepted_records"], 1)

    def test_batches_to_folded_lines_converter(self) -> None:
        """Confirm serialized sampler batches convert cleanly to folded lines."""
        records = to_records(["a;b;c 3", "x;y 2"])
        batches = list(encode_batches(records, pid=99, batch_size=1))
        batches.append('{"type": "window_end"}')
        lines = batches_to_folded_lines(batches)
        self.assertEqual(sorted(lines), ["a;b;c 3", "x;y 2"])

    def test_ingest_rejects_invalid_lines_with_422(self) -> None:
        """Confirm POST /telemetry/ingest returns 422 on malformed folded lines."""
        with TestClient(app) as client:
            for bad in ({"lines": ["not_a_folded_line"]}, {"lines": ["a;b 0"]}, {"lines": ["   "]}):
                resp = client.post("/telemetry/ingest", json=bad)
                self.assertEqual(resp.status_code, 422)

    async def test_real_sampler_and_blocker_forwarding_validates_schema(self) -> None:
        """Forward real sampler folded lines, asyncio snapshots, and blocker alerts."""
        bridge = LiveTelemetryBridge(interval_seconds=0.06, mode="wall")
        client = _FakeWebSocket()
        await bridge.connect(client)
        self.assertTrue(bridge.is_streaming)

        try:
            # 1. Feed real sampler-formatted folded stacks into the live session.
            records = to_records([
                "uvicorn.main;simulator.routes.stress.trigger_cpu_stress;_run_cpu_workload 9",
                "uvicorn.main;simulator.routes.stress.trigger_cpu_stress;_run_cpu_workload 4",
            ])
            folded_lines = to_folded_text(records).splitlines()
            accepted = await bridge.ingest_external_lines(folded_lines)
            self.assertGreaterEqual(accepted, 1)

            # 2. Trigger a real 30ms synchronous sleep inside an async coroutine so
            # CoroBlockerHook captures an actual blocker_alert event.
            async def _blocking_coro() -> None:
                time.sleep(0.03)

            await asyncio.create_task(_blocking_coro())
            await asyncio.sleep(0.14)

            events = [msg["event"] for msg in client.sent_messages]
            self.assertIn("status", events)
            self.assertIn("stack_update", events)
            self.assertIn("blocker_alert", events)

            for msg in client.sent_messages:
                self.validator.validate(msg)
        finally:
            await bridge.shutdown()

    async def test_multi_client_disconnect_and_reconnect_lifecycle(self) -> None:
        """Confirm multi-client broadcast, pruning, stop on empty, and clean reconnect."""
        bridge = LiveTelemetryBridge(interval_seconds=0.05, mode="cpu")
        client_a = _FakeWebSocket()
        client_b = _FakeWebSocket()
        broken = _FakeWebSocket(fail_on_send=False)

        await bridge.connect(client_a)
        await bridge.connect(client_b)
        await bridge.connect(broken)
        self.assertEqual(bridge.client_count, 3)
        self.assertTrue(bridge.is_streaming)

        broken.fail_on_send = True
        await asyncio.sleep(0.12)

        self.assertEqual(bridge.client_count, 2)
        self.assertGreaterEqual(len(client_a.sent_messages), 2)
        self.assertGreaterEqual(len(client_b.sent_messages), 2)

        await bridge.disconnect(client_a)
        self.assertTrue(bridge.is_streaming)
        await bridge.disconnect(client_b)
        self.assertEqual(bridge.client_count, 0)
        self.assertFalse(bridge.is_streaming)

        # Reconnect should start a single fresh stream without errors or duplicates.
        client_c = _FakeWebSocket()
        await bridge.connect(client_c)
        self.assertEqual(bridge.client_count, 1)
        self.assertTrue(bridge.is_streaming)
        await asyncio.sleep(0.08)
        self.assertGreaterEqual(len(client_c.sent_messages), 2)

        await bridge.shutdown()
        self.assertFalse(bridge.is_streaming)
        self.assertTrue(client_c.closed)

    async def test_malformed_messages_are_rejected_safely(self) -> None:
        """Confirm schema-invalid messages are dropped without crashing the stream."""
        bridge = LiveTelemetryBridge(interval_seconds=0.1, mode="wall")
        client = _FakeWebSocket()
        await bridge.connect(client)
        initial_count = len(client.sent_messages)

        try:
            valid_status = bridge._session.window.build_status_message("running", "ok")
            await bridge._on_batch([
                "not-a-dict",  # type: ignore[list-item]
                {"event": "unknown_event", "timestamp": "bad", "data": {}},
                valid_status,
            ])
            self.assertEqual(bridge.rejected_messages, 2)
            self.assertEqual(len(client.sent_messages), initial_count + 1)
            self.validator.validate(client.sent_messages[-1])
        finally:
            await bridge.shutdown()

    async def test_external_ingest_endpoint_accepts_folded_lines(self) -> None:
        """Confirm POST /telemetry/ingest accepts folded-stack lines cleanly."""
        resp = await ingest_external_folded_stacks(
            ExternalFoldedIngestRequest(lines=["main;worker 5", "main;io 2"])
        )
        self.assertEqual(resp.status, "accepted")
        self.assertEqual(resp.accepted_records, 2)
        self.assertEqual(resp.source, "external_sampler_ingest")


if __name__ == "__main__":
    unittest.main()
