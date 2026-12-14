"""Tests for modular Week 2 BlockerTimer -> BlockerFilter -> AlertEmitter pipeline."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import time
import unittest

import jsonschema

from aggregator.alert_emitter import AlertEmitter, parse_coroutine_location
from aggregator.blocker_filter import BlockerFilter
from aggregator.blocker_timer import BlockerTimer

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


def _load_schema() -> dict:
    with SCHEMA_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


class TestWeek2ModularBlockerPipeline(unittest.IsolatedAsyncioTestCase):
    """Verifies Week 2 Day 1-3 deliverables: blocker_timer, blocker_filter, alert_emitter."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.validator = jsonschema.Draft202012Validator(_load_schema())

    async def test_timer_filter_and_emitter_live_loop_pipeline(self) -> None:
        delivered: list[dict] = []

        with BlockerTimer(pid=6161, threshold_ms=20.0, critical_ms=50.0) as timer:
            async def fast_async() -> None:
                await asyncio.sleep(0.005)

            async def slow_sync_db() -> None:
                time.sleep(0.032)

            await fast_async()
            await slow_sync_db()

        # Also add manual sub-threshold + over-threshold events to exercise filter boundary.
        timer.record_slice("routes.py:ok_route:10", 15.0)
        timer.record_slice("routes.py:crit_route:42", 62.5)

        blocker_filter = BlockerFilter(threshold_ms=20.0, critical_ms=50.0, cooldown_ms=100.0)
        filtered = blocker_filter.filter_events(timer.get_events())
        self.assertGreaterEqual(len(filtered), 2)
        self.assertTrue(all(item["duration_ms"] > 20.0 for item in filtered))

        emitter = AlertEmitter(
            pid=6161,
            threshold_ms=20.0,
            critical_ms=50.0,
            sink_fn=delivered.extend,
        )
        json_text = emitter.emit_json(filtered, as_websocket=True)
        parsed = json.loads(json_text)
        self.assertEqual(len(parsed), len(delivered))

        for msg in parsed:
            self.validator.validate(msg)
            self.assertEqual(msg["event"], "blocker_alert")
            loc = emitter.describe_location(msg["data"]["coroutine"])
            self.assertTrue(loc["file"])
            self.assertTrue(loc["function"])

    def test_emitter_catches_sink_failure_and_parses_locations(self) -> None:
        def broken_sink(_batch: list[dict]) -> None:
            raise ConnectionError("WebSocket server offline")

        emitter = AlertEmitter(pid=6262, threshold_ms=20.0, sink_fn=broken_sink)
        batch = emitter.emit_batch(
            [{"coroutine": "payments.py:charge_card:88", "duration_ms": 54.0}],
            as_websocket=True,
        )
        self.assertEqual(len(batch), 1)
        self.validator.validate(batch[0])
        self.assertEqual(emitter.errors_caught, 1)
        self.assertIn("ConnectionError", emitter.last_error or "")

        loc = parse_coroutine_location("payments.py:charge_card:88")
        self.assertEqual(loc, {"file": "payments.py", "function": "charge_card", "line": 88})


if __name__ == "__main__":
    unittest.main(verbosity=2)
