"""Tests for sys.monitoring coroutine blocker hook and folded-stack parser."""

from __future__ import annotations

import asyncio
from datetime import datetime
import json
from pathlib import Path
import sys
import time
import unittest

import jsonschema

from aggregator.snapshot_processor import SnapshotProcessor
from sampler.blocker_hook import CoroBlockerHook

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


def _load_schema() -> dict:
    with SCHEMA_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


class TestCoroBlockerHook(unittest.IsolatedAsyncioTestCase):
    """Validates sys.monitoring (PEP 669, Python 3.12+) coroutine blocker detection."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.validator = jsonschema.Draft202012Validator(_load_schema())

    def assert_valid_schema(self, payload: dict) -> None:
        self.validator.validate(payload)
        datetime.fromisoformat(payload["timestamp"].replace("Z", "+00:00"))

    async def test_sys_monitoring_attributes_inner_blocking_coroutine(self) -> None:
        async def fast_async_helper() -> None:
            await asyncio.sleep(0.005)

        async def inner_blocking_step() -> None:
            # Synchronous sleep inside an async def must trigger a critical alert.
            time.sleep(0.06)

        async def outer_handler() -> None:
            await fast_async_helper()
            await inner_blocking_step()

        with CoroBlockerHook(threshold_ms=20.0, critical_ms=50.0) as hook:
            await outer_handler()

        alerts = hook.alerts
        self.assertGreaterEqual(len(alerts), 1)
        self.assertTrue(any("inner_blocking_step" in a["coroutine"] for a in alerts))
        self.assertFalse(any("outer_handler" in a["coroutine"] for a in alerts))
        self.assertFalse(any("fast_async_helper" in a["coroutine"] for a in alerts))

        for alert in alerts:
            self.assertEqual(alert["type"], "blocker_alert")
            self.assertEqual(alert["severity"], "critical")
            self.assertGreater(alert["duration_ms"], 20.0)
            self.assert_valid_schema(alert)
            self.assert_valid_schema(hook.to_websocket_message(alert))

    async def test_hook_releases_tool_id_on_stop(self) -> None:
        hook = CoroBlockerHook(threshold_ms=20.0, critical_ms=50.0)
        hook.start()
        tool_id = hook._tool_id
        self.assertIsNotNone(tool_id)
        assert tool_id is not None
        self.assertEqual(sys.monitoring.get_tool(tool_id), "tachyonpulse_blocker_hook")

        alerts = hook.stop()
        self.assertEqual(alerts, [])
        self.assertIsNone(sys.monitoring.get_tool(tool_id))


class TestFoldedStackParser(unittest.TestCase):
    """Validates raw folded-stack line parsing and batch WebSocket formatting."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.validator = jsonschema.Draft202012Validator(_load_schema())

    def assert_valid_schema(self, payload: dict) -> None:
        self.validator.validate(payload)
        datetime.fromisoformat(payload["timestamp"].replace("Z", "+00:00"))

    def test_parse_and_aggregate_folded_lines(self) -> None:
        raw_folded = """
        # comment line should be ignored
        main;router;db_query 12
        main;router;json_encode 8

        main;router;db_query 5
        """
        processor = SnapshotProcessor()
        parsed = processor.parse_folded_lines(raw_folded, pid=4040, mode="cpu")
        self.assertEqual(len(parsed), 3)
        for sample in parsed:
            self.assert_valid_schema(sample)

        aggregates = processor.process_folded_lines(raw_folded, pid=4040, mode="cpu")
        self.assertEqual(len(aggregates), 2)
        self.assertEqual(aggregates[0]["stack"], "main;router;db_query")
        self.assertEqual(aggregates[0]["sample_count"], 17)
        self.assertAlmostEqual(aggregates[0]["percentage"], 68.0, places=2)
        self.assertAlmostEqual(aggregates[1]["percentage"], 32.0, places=2)

        for agg in aggregates:
            self.assert_valid_schema(agg)

        sample_alert = {
            "type": "blocker_alert",
            "timestamp": aggregates[0]["timestamp"],
            "pid": 4040,
            "duration_ms": 54.2,
            "threshold_ms": 20.0,
            "coroutine": "routes.py:stress_block:18",
            "message": "Event loop blocked for 54.20ms (threshold 20.00ms) in routes.py:stress_block:18",
            "severity": "critical",
        }
        batch = processor.build_batch_messages(aggregates, [sample_alert])
        self.assertEqual(len(batch), 3)
        for msg in batch:
            self.assert_valid_schema(msg)

    def test_rejects_malformed_folded_line(self) -> None:
        processor = SnapshotProcessor()
        with self.assertRaises(ValueError):
            processor.parse_folded_lines("invalid_line_without_count", pid=10)


if __name__ == "__main__":
    unittest.main(verbosity=2)
