"""Automated tests for Day 5 mock WebSocket telemetry server and schema compliance."""

import asyncio
import json
from pathlib import Path
from typing import Any
import unittest

from fastapi.routing import APIRoute, APIWebSocketRoute
from jsonschema import Draft202012Validator, FormatChecker

from simulator.main import app
from simulator.ws_mock_server import (
    STREAM_INTERVAL_SECONDS,
    MockTelemetryGenerator,
    WebSocketConnectionManager,
)

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


class _FakeWebSocket:
    """Minimal async WebSocket test double for connection manager tests."""

    def __init__(self, fail_on_send: bool = False) -> None:
        self.accepted = False
        self.closed = False
        self.fail_on_send = fail_on_send
        self.sent_messages: list[dict[str, Any]] = []

    async def accept(self) -> None:
        self.accepted = True

    async def send_json(self, data: dict[str, Any]) -> None:
        if self.fail_on_send:
            raise RuntimeError("Simulated client send failure")
        self.sent_messages.append(data)

    async def close(self, code: int = 1000) -> None:
        self.closed = True


class SimulatorWebSocketTests(unittest.IsolatedAsyncioTestCase):
    """Verify WebSocket route registration, schema compliance, and client lifecycle."""

    @classmethod
    def setUpClass(cls) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.validator = Draft202012Validator(schema, format_checker=FormatChecker())

    def test_ws_route_and_rest_routes_registered(self) -> None:
        """Confirm /ws/stream and all existing REST routes are registered."""
        rest_paths = {
            route.path for route in app.routes if isinstance(route, APIRoute)
        }
        ws_paths = {
            route.path for route in app.routes if isinstance(route, APIWebSocketRoute)
        }
        self.assertIn("/ws/stream", ws_paths)
        for expected in (
            "/health",
            "/stress/cpu",
            "/stress/memory",
            "/stress/block",
            "/stress/timeout",
        ):
            self.assertIn(expected, rest_paths)
        self.assertEqual(STREAM_INTERVAL_SECONDS, 2.0)

    def test_generated_messages_match_shared_schema(self) -> None:
        """Validate status, stack_update, and blocker_alert payloads against schema.json."""
        generator = MockTelemetryGenerator(pid=4242)
        status_msg = generator.build_status_message("connected", "Connected.")
        self.validator.validate(status_msg)

        messages = [generator.next_message() for _ in range(6)]
        events = [msg["event"] for msg in messages]
        self.assertIn("stack_update", events)
        self.assertIn("blocker_alert", events)

        severities = {
            msg["data"]["severity"]
            for msg in messages
            if msg["event"] == "blocker_alert"
        }
        self.assertEqual(severities, {"warning", "critical"})

        for msg in messages:
            self.validator.validate(msg)

    async def test_multi_client_broadcast_and_disconnect_cleanup(self) -> None:
        """Confirm multiple clients receive broadcasts and dead clients are removed."""
        manager = WebSocketConnectionManager(interval_seconds=0.05)
        client_a = _FakeWebSocket()
        client_b = _FakeWebSocket()
        broken_client = _FakeWebSocket(fail_on_send=False)

        await manager.connect(client_a)
        await manager.connect(client_b)
        await manager.connect(broken_client)
        self.assertEqual(manager.client_count, 3)
        self.assertTrue(manager.is_streaming)

        # Simulate broken_client failing on the next broadcast.
        broken_client.fail_on_send = True
        await asyncio.sleep(0.14)

        self.assertEqual(manager.client_count, 2)
        self.assertGreaterEqual(len(client_a.sent_messages), 2)
        self.assertGreaterEqual(len(client_b.sent_messages), 2)

        for msg in client_a.sent_messages:
            self.validator.validate(msg)

        await manager.disconnect(client_a)
        self.assertEqual(manager.client_count, 1)
        self.assertTrue(manager.is_streaming)

        await manager.disconnect(client_b)
        self.assertEqual(manager.client_count, 0)
        self.assertFalse(manager.is_streaming)

    async def test_shutdown_closes_clients_and_stops_stream(self) -> None:
        """Confirm manager.shutdown() closes connected clients and stops streaming."""
        manager = WebSocketConnectionManager(interval_seconds=0.05)
        client = _FakeWebSocket()
        await manager.connect(client)
        self.assertTrue(manager.is_streaming)

        await manager.shutdown()
        self.assertTrue(client.closed)
        self.assertEqual(manager.client_count, 0)
        self.assertFalse(manager.is_streaming)


if __name__ == "__main__":
    unittest.main()
