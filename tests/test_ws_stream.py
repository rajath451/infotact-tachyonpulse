"""Week 3 Day 5 tests: graceful WebSocket disconnects, idle clients, and stopped targets."""

import asyncio
import json
from pathlib import Path
from typing import Any
import unittest
from unittest.mock import patch

from fastapi import WebSocketDisconnect
from jsonschema import Draft202012Validator, FormatChecker

from simulator.telemetry_bridge import LiveTelemetryBridge
from simulator.ws_server import ProfileConnectionManager, profile_manager, websocket_profile_endpoint

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


class _ResilientFakeWebSocket:
    """Async WebSocket test double simulating idle clients and abrupt disconnects."""

    def __init__(
        self,
        fail_on_send: bool = False,
        receive_exc: BaseException | None = None,
    ) -> None:
        self.accepted = False
        self.closed = False
        self.fail_on_send = fail_on_send
        self.receive_exc = receive_exc
        self.sent_messages: list[dict[str, Any]] = []

    async def accept(self) -> None:
        self.accepted = True

    async def send_json(self, data: dict[str, Any]) -> None:
        if self.fail_on_send:
            raise OSError("Broken pipe during send")
        self.sent_messages.append(data)

    async def receive(self) -> dict[str, Any]:
        if self.receive_exc is not None:
            raise self.receive_exc
        await asyncio.sleep(0.05)
        raise WebSocketDisconnect(code=1000)

    async def close(self, code: int = 1000) -> None:
        self.closed = True


class WebSocketResilienceTests(unittest.IsolatedAsyncioTestCase):
    """Verify disconnect, idle-client, and stopped-target resilience."""

    @classmethod
    def setUpClass(cls) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.validator = Draft202012Validator(schema, format_checker=FormatChecker())

    async def test_abrupt_disconnect_mid_broadcast_does_not_crash(self) -> None:
        """Broken client during broadcast is pruned while healthy idle client stays active."""
        manager = ProfileConnectionManager(interval_seconds=0.05)
        healthy_idle = _ResilientFakeWebSocket()
        broken = _ResilientFakeWebSocket()

        await manager.connect(healthy_idle)
        await manager.connect(broken)
        self.assertEqual(manager.client_count, 2)

        broken.fail_on_send = True
        await asyncio.sleep(0.12)

        self.assertEqual(manager.client_count, 1)
        self.assertTrue(manager.broadcaster.is_running)
        self.assertGreaterEqual(len(healthy_idle.sent_messages), 2)
        for msg in healthy_idle.sent_messages:
            self.validator.validate(msg)

        await manager.shutdown()
        self.assertEqual(manager.client_count, 0)
        self.assertFalse(manager.broadcaster.is_running)

    async def test_endpoint_handles_idle_and_oserror_disconnect_cleanly(self) -> None:
        """websocket_profile_endpoint cleans up on WebSocketDisconnect and OSError."""
        idle_ws = _ResilientFakeWebSocket(receive_exc=None)
        os_err_ws = _ResilientFakeWebSocket(receive_exc=OSError("Connection reset by peer"))

        try:
            await websocket_profile_endpoint(idle_ws)
            await websocket_profile_endpoint(os_err_ws)
            self.assertEqual(profile_manager.client_count, 0)
            self.assertFalse(profile_manager.broadcaster.is_running)
        finally:
            await profile_manager.shutdown()

    async def test_stopped_target_process_emits_schema_valid_status(self) -> None:
        """ProcessLookupError during sampling emits status='stopped' without crashing."""
        manager = ProfileConnectionManager(interval_seconds=0.05)
        client = _ResilientFakeWebSocket()
        await manager.connect(client)

        try:
            with patch.object(
                manager.broadcaster._session,
                "capture_async_snapshot",
                side_effect=ProcessLookupError("PID 99999 exited"),
            ):
                sent = await manager.broadcaster.broadcast_once()
                self.assertEqual(sent, 0)

            stopped_msgs = [
                m
                for m in client.sent_messages
                if m.get("event") == "status" and m.get("data", {}).get("status") == "stopped"
            ]
            self.assertEqual(len(stopped_msgs), 1)
            self.validator.validate(stopped_msgs[0])
        finally:
            await manager.shutdown()

    async def test_live_bridge_handles_stopped_target_process(self) -> None:
        """LiveTelemetryBridge emits status='stopped' on ProcessLookupError without crashing."""
        bridge = LiveTelemetryBridge(interval_seconds=0.05)
        client = _ResilientFakeWebSocket()
        await bridge.connect(client)

        try:
            with patch.object(
                bridge._session,
                "capture_async_snapshot",
                side_effect=ProcessLookupError("Target PID 88888 stopped"),
            ):
                await bridge._sample_tick(bridge._session)

            stopped_msgs = [
                m
                for m in client.sent_messages
                if m.get("event") == "status" and m.get("data", {}).get("status") == "stopped"
            ]
            self.assertEqual(len(stopped_msgs), 1)
            self.validator.validate(stopped_msgs[0])
        finally:
            await bridge.shutdown()


if __name__ == "__main__":
    unittest.main()
