"""Day 7 verification tests for schema-compliant blocker_alert payloads on a live asyncio loop."""

from __future__ import annotations

import asyncio
from datetime import datetime
import json
from pathlib import Path
import time
import unittest

import jsonschema

from sampler.blocker_detector import EventLoopBlockerDetector
from sampler.blocker_hook import CoroBlockerHook

try:
    import tachyonpulse_aggregator as rust_agg
except ImportError:  # pragma: no cover - optional when native Rust extension is not built
    rust_agg = None

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


def _load_schema() -> dict:
    with SCHEMA_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


class TestDay7BlockerJsonPayloads(unittest.IsolatedAsyncioTestCase):
    """Verifies warning/critical blocker alerts and WebSocket JSON payloads against docs/schema.json."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.validator = jsonschema.Draft202012Validator(_load_schema())

    def assert_valid_schema_json(self, payload: dict) -> dict:
        serialized = json.dumps(payload)
        roundtrip = json.loads(serialized)
        self.validator.validate(roundtrip)
        datetime.fromisoformat(roundtrip["timestamp"].replace("Z", "+00:00"))
        return roundtrip

    async def test_heartbeat_detector_formats_warning_and_critical_ws_payloads(self) -> None:
        detector = EventLoopBlockerDetector(
            pid=9191,
            threshold_ms=20.0,
            critical_ms=50.0,
            probe_interval_ms=5.0,
        )
        detector.start()
        try:
            async def healthy_task() -> None:
                await asyncio.sleep(0.005)

            async def warning_stall_route() -> None:
                time.sleep(0.03)

            async def critical_stall_route() -> None:
                time.sleep(0.06)

            await healthy_task()
            await asyncio.sleep(0.01)
            await warning_stall_route()
            await asyncio.sleep(0.01)
            await critical_stall_route()
            await asyncio.sleep(0.01)
        finally:
            alerts = await detector.stop()

        self.assertGreaterEqual(len(alerts), 2)
        severities = {alert["severity"] for alert in alerts}
        self.assertIn("warning", severities)
        self.assertIn("critical", severities)

        for alert in alerts:
            raw_checked = self.assert_valid_schema_json(alert)
            self.assertEqual(raw_checked["pid"], 9191)
            self.assertEqual(raw_checked["threshold_ms"], 20.0)

            ws_msg = detector.to_websocket_message(alert)
            ws_checked = self.assert_valid_schema_json(ws_msg)
            self.assertEqual(ws_checked["event"], "blocker_alert")
            self.assertEqual(ws_checked["data"]["coroutine"], alert["coroutine"])

    async def test_sys_monitoring_hook_emits_schema_valid_ws_payloads_on_loop(self) -> None:
        with CoroBlockerHook(pid=9292, threshold_ms=20.0, critical_ms=50.0) as hook:
            async def non_blocking_io() -> None:
                await asyncio.sleep(0.005)

            async def sync_blocking_io() -> None:
                time.sleep(0.055)

            async def outer_route() -> None:
                await sync_blocking_io()

            await non_blocking_io()
            await outer_route()

        self.assertEqual(len(hook.alerts), 1)
        alert = hook.alerts[0]
        self.assertEqual(alert["severity"], "critical")
        self.assertIn("sync_blocking_io", alert["coroutine"])
        self.assertTrue(alert["coroutine"].split(":")[-1].isdigit())
        self.assertEqual(alert["culprit"], "test_blocker.py:sync_blocking_io")
        self.assertIn(";", alert["stack"])
        self.assertIn("test_blocker.py:outer_route", alert["stack"])
        self.assertTrue(alert["stack"].endswith("test_blocker.py:sync_blocking_io"))
        # Must match independent live sampler frame format that reports inner line :95.
        live_sampler_stack = "runners.py:run:128;test_blocker.py:sync_blocking_io:95"
        self.assertIn(alert["culprit"], live_sampler_stack)

        self.assert_valid_schema_json(alert)
        ws_msg = hook.to_websocket_message(alert)
        ws_checked = self.assert_valid_schema_json(ws_msg)
        self.assertEqual(ws_checked["event"], "blocker_alert")
        self.assertEqual(ws_checked["data"]["pid"], 9292)

    @unittest.skipIf(rust_agg is None, "tachyonpulse_aggregator Rust extension is not installed")
    def test_rust_and_python_blocker_json_schemas_match(self) -> None:
        self.assertIsNone(rust_agg.evaluate_blocker("routes.py:fast_route:5", 15.0, 20.0, 50.0, 9393))

        warn_alert = rust_agg.evaluate_blocker("routes.py:warn_route:12", 32.5, 20.0, 50.0, 9393)
        self.assertIsNotNone(warn_alert)
        self.assertEqual(warn_alert["severity"], "warning")
        self.assertEqual(warn_alert["culprit"], "routes.py:warn_route")
        self.assertEqual(warn_alert["stack"], "routes.py:warn_route")
        self.assert_valid_schema_json(warn_alert)

        crit_alert = rust_agg.evaluate_blocker(
            "routes.py:crit_route:25",
            64.0,
            20.0,
            50.0,
            9393,
            stack="routes.py:app;routes.py:crit_route",
            culprit="routes.py:crit_route",
        )
        self.assertIsNotNone(crit_alert)
        self.assertEqual(crit_alert["severity"], "critical")
        self.assertEqual(crit_alert["stack"], "routes.py:app;routes.py:crit_route")
        self.assertEqual(crit_alert["culprit"], "routes.py:crit_route")
        self.assert_valid_schema_json(crit_alert)

        ws_envelope = {
            "event": "blocker_alert",
            "timestamp": crit_alert["timestamp"],
            "data": crit_alert,
        }
        ws_checked = self.assert_valid_schema_json(ws_envelope)
        self.assertEqual(ws_checked["data"]["pid"], 9393)


if __name__ == "__main__":
    unittest.main(verbosity=2)
