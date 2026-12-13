"""Day 9 tests for blocker alert cooldown throttling and offender summaries."""

from __future__ import annotations

import json
from pathlib import Path
import time
import unittest

import jsonschema

from sampler.blocker_detector import EventLoopBlockerDetector
from sampler.blocker_hook import CoroBlockerHook

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


def _load_schema() -> dict:
    with SCHEMA_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


class TestBlockerCooldownAndSummary(unittest.IsolatedAsyncioTestCase):
    """Verifies alert cooldown deduplication, summary accounting, and schema validity."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.validator = jsonschema.Draft202012Validator(_load_schema())

    def test_detector_cooldown_throttles_repeats_and_preserves_summary(self) -> None:
        detector = EventLoopBlockerDetector(
            pid=7101,
            threshold_ms=20.0,
            critical_ms=50.0,
            cooldown_ms=250.0,
        )

        emitted_first = detector.record_block("routes.py:slow_card:12", 35.0)
        suppressed_one = detector.record_block("routes.py:slow_card:12", 45.0)
        suppressed_two = detector.record_block("routes.py:slow_card:12", 62.0)
        other_route = detector.record_block("routes.py:heavy_report:40", 28.0)

        self.assertIsNotNone(emitted_first)
        self.assertIsNone(suppressed_one)
        self.assertIsNone(suppressed_two)
        self.assertIsNotNone(other_route)

        self.assertEqual(len(detector.alerts), 2)
        self.assertEqual(detector.suppressed_count, 2)

        for alert in detector.alerts:
            self.validator.validate(alert)
            self.validator.validate(detector.to_websocket_message(alert))

        summary = detector.get_offender_summary()
        self.assertEqual(len(summary), 2)
        self.assertEqual(summary[0]["coroutine"], "routes.py:slow_card:12")
        self.assertEqual(summary[0]["total_blocks"], 3)
        self.assertEqual(summary[0]["emitted_alerts"], 1)
        self.assertEqual(summary[0]["suppressed_alerts"], 2)
        self.assertEqual(summary[0]["max_duration_ms"], 62.0)

    def test_detector_emits_again_after_cooldown_expires(self) -> None:
        detector = EventLoopBlockerDetector(pid=7102, threshold_ms=20.0, cooldown_ms=25.0)
        first = detector.record_block("worker.py:sync_io:9", 30.0)
        second_suppressed = detector.record_block("worker.py:sync_io:9", 31.0)
        time.sleep(0.035)
        third_after_expiry = detector.record_block("worker.py:sync_io:9", 32.0)

        self.assertIsNotNone(first)
        self.assertIsNone(second_suppressed)
        self.assertIsNotNone(third_after_expiry)
        self.assertEqual(len(detector.alerts), 2)
        self.assertEqual(detector.suppressed_count, 1)

    async def test_coro_hook_cooldown_on_live_asyncio_loop(self) -> None:
        with CoroBlockerHook(pid=7103, threshold_ms=20.0, critical_ms=50.0, cooldown_ms=300.0) as hook:
            async def repeated_blocker() -> None:
                time.sleep(0.025)

            for _ in range(3):
                await repeated_blocker()

        self.assertEqual(len(hook.alerts), 1)
        self.assertEqual(hook.suppressed_count, 2)

        summary = hook.get_offender_summary()
        self.assertEqual(summary[0]["total_blocks"], 3)
        self.assertEqual(summary[0]["emitted_alerts"], 1)
        self.assertEqual(summary[0]["suppressed_alerts"], 2)

        self.validator.validate(hook.alerts[0])
        self.validator.validate(hook.to_websocket_message(hook.alerts[0]))

    def test_invalid_cooldown_rejected(self) -> None:
        with self.assertRaises(ValueError):
            EventLoopBlockerDetector(cooldown_ms=-5.0)
        with self.assertRaises(ValueError):
            CoroBlockerHook(cooldown_ms=-1.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
