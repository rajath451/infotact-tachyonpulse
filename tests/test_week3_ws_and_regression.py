"""Unit and integration tests for Week 3 Days 1-3 (/ws/profile, broadcaster, regression)."""

import asyncio
import json
from pathlib import Path
import time
from typing import Any
import unittest

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker
from pydantic import ValidationError

from simulator.main import app, health_check
from simulator.routes.regression import (
    MAX_ITERATIONS,
    MAX_REGRESSION_MULTIPLIER,
    RegressionRequest,
    get_regression_status,
    trigger_cpu_regression,
)
from simulator.telemetry_bridge import LiveTelemetryBridge
from simulator.ws_broadcaster import BROADCAST_INTERVAL_SECONDS
from simulator.ws_server import ProfileConnectionManager

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


class _FakeProfileSocket:
    """Minimal async WebSocket double for ProfileConnectionManager tests."""

    def __init__(self, fail_on_send: bool = False) -> None:
        self.accepted = False
        self.closed = False
        self.fail_on_send = fail_on_send
        self.sent_messages: list[dict[str, Any]] = []

    async def accept(self) -> None:
        self.accepted = True

    async def send_json(self, data: dict[str, Any]) -> None:
        if self.fail_on_send:
            raise RuntimeError("Simulated WebSocket send failure")
        self.sent_messages.append(data)

    async def close(self, code: int = 1000) -> None:
        self.closed = True


class Week3WsAndRegressionTests(unittest.IsolatedAsyncioTestCase):
    """Verify /ws/profile, TelemetryBroadcaster, and Commit B CPU regression route."""

    @classmethod
    def setUpClass(cls) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.validator = Draft202012Validator(schema, format_checker=FormatChecker())

    def test_week3_routes_registered(self) -> None:
        """Confirm /regression/* in OpenAPI paths and /ws/profile via TestClient."""
        paths = app.openapi().get("paths", {})
        self.assertIn("/regression/cpu", paths)
        self.assertIn("/regression/status", paths)
        self.assertEqual(BROADCAST_INTERVAL_SECONDS, 2.0)

        with TestClient(app) as client:
            with client.websocket_connect("/ws/profile") as ws:
                msg = ws.receive_json()
                self.validator.validate(msg)
                self.assertEqual(msg["event"], "status")

    def test_regression_request_validation_bounds(self) -> None:
        """Confirm RegressionRequest enforces iteration and multiplier bounds."""
        with self.assertRaises(ValidationError):
            RegressionRequest(iterations=0)
        with self.assertRaises(ValidationError):
            RegressionRequest(iterations=MAX_ITERATIONS + 1)
        with self.assertRaises(ValidationError):
            RegressionRequest(regression_multiplier=MAX_REGRESSION_MULTIPLIER + 1)

    async def test_ws_profile_connection_manager_and_broadcaster(self) -> None:
        """Confirm /ws/profile tracks clients, broadcasts valid frames, and stops cleanly."""
        manager = ProfileConnectionManager(interval_seconds=0.05)
        client_1 = _FakeProfileSocket()
        client_2 = _FakeProfileSocket()

        await manager.connect(client_1)
        await manager.connect(client_2)
        self.assertEqual(manager.client_count, 2)
        self.assertEqual(len(manager.active_connections), 2)
        self.assertTrue(manager.broadcaster.is_running)

        # Trigger a brief blocker inside the loop so broadcaster captures a blocker_alert too.
        async def _short_block() -> None:
            time.sleep(0.03)

        await asyncio.create_task(_short_block())
        await asyncio.sleep(0.12)

        self.assertGreaterEqual(len(client_1.sent_messages), 2)
        self.assertGreaterEqual(len(client_2.sent_messages), 2)
        for msg in client_1.sent_messages:
            self.validator.validate(msg)

        await manager.disconnect(client_1)
        self.assertEqual(manager.client_count, 1)
        self.assertTrue(manager.broadcaster.is_running)

        await manager.disconnect(client_2)
        self.assertEqual(manager.client_count, 0)
        self.assertFalse(manager.broadcaster.is_running)

        await manager.shutdown()

    async def test_regression_baseline_vs_commit_b_and_responsiveness(self) -> None:
        """Confirm Commit B regression does heavier work off-loop while /health stays fast."""
        status_info = await get_regression_status()
        self.assertEqual(status_info["status"], "ready")

        baseline = await trigger_cpu_regression(
            RegressionRequest(commit="baseline", iterations=200)
        )
        self.assertEqual(baseline.status, "completed")
        self.assertEqual(baseline.commit, "baseline")
        self.assertEqual(baseline.regression_multiplier, 1)

        reg_task = asyncio.create_task(
            trigger_cpu_regression(
                RegressionRequest(commit="regression", iterations=200, regression_multiplier=4)
            )
        )
        await asyncio.sleep(0.02)
        health = await asyncio.wait_for(health_check(), timeout=0.2)
        self.assertEqual(health["status"], "healthy")

        regression = await reg_task
        self.assertEqual(regression.status, "completed")
        self.assertEqual(regression.commit, "regression")
        self.assertEqual(regression.regression_multiplier, 4)
        self.assertGreater(regression.elapsed_ms, baseline.elapsed_ms)

    async def test_live_bridge_forwards_track_a_stacks_to_broadcaster(self) -> None:
        """Confirm Track A folded stacks ingested via bridge broadcast on /ws/profile."""
        manager = ProfileConnectionManager(interval_seconds=0.05)
        bridge = LiveTelemetryBridge(interval_seconds=0.2)
        bridge.register_broadcaster(manager.broadcaster)
        client = _FakeProfileSocket()

        await manager.connect(client)
        try:
            accepted = await bridge.ingest_external_lines([
                "uvicorn.main;regression.trigger_cpu_regression;_commit_b_regression_path 11"
            ])
            self.assertEqual(accepted, 1)
            await asyncio.sleep(0.12)

            stack_msgs = [m for m in client.sent_messages if m.get("event") == "stack_update"]
            self.assertGreaterEqual(len(stack_msgs), 1)
            self.assertTrue(
                any("_commit_b_regression_path" in m["data"]["stack"] for m in stack_msgs)
            )
            for msg in client.sent_messages:
                self.validator.validate(msg)
        finally:
            await manager.shutdown()
            await bridge.shutdown()


if __name__ == "__main__":
    unittest.main()
