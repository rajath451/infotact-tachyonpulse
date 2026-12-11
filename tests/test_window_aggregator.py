"""Tests for 2-second WindowAggregator, 10k-sample stress, and ResourceTracker."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import time
import unittest

import jsonschema

from aggregator.performance_analyzer import PerformanceAnalyzer, ResourceTracker
from aggregator.window_aggregator import WindowAggregator
from sampler.async_profiler import utc_now_iso

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


def _load_schema() -> dict:
    with SCHEMA_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


class TestWindowAggregatorAndResources(unittest.TestCase):
    """Validates rolling window batching, high-volume aggregation, and resource metrics."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.validator = jsonschema.Draft202012Validator(_load_schema())

    def assert_valid_schema(self, payload: dict) -> None:
        self.validator.validate(payload)
        datetime.fromisoformat(payload["timestamp"].replace("Z", "+00:00"))

    def test_window_flush_resets_buffer_and_validates_schema(self) -> None:
        win = WindowAggregator(pid=5050, mode="wall", window_seconds=2.0)
        win.add_folded_lines(
            [
                "uvicorn;app;route_home 6",
                "uvicorn;app;route_cpu 4",
            ]
        )
        win.add_alert(
            {
                "type": "blocker_alert",
                "timestamp": utc_now_iso(),
                "pid": 5050,
                "duration_ms": 52.4,
                "threshold_ms": 20.0,
                "coroutine": "routes.py:stress_block:12",
                "message": "Event loop blocked for 52.40ms (threshold 20.00ms) in routes.py:stress_block:12",
                "severity": "critical",
            }
        )

        self.assertFalse(win.should_flush(win._window_start + 0.5))
        self.assertTrue(win.should_flush(win._window_start + 2.05))

        flushed = win.flush(include_status=True, status="running")
        self.assertEqual(flushed["total_samples"], 10)
        self.assertEqual(len(flushed["aggregates"]), 2)
        self.assertEqual(len(flushed["alerts"]), 1)
        self.assertEqual(len(flushed["messages"]), 4)

        for msg in flushed["messages"]:
            self.assert_valid_schema(msg)

        # Second flush immediately after should be empty except optional status.
        second = win.flush(include_status=True, status="stopped")
        self.assertEqual(second["total_samples"], 0)
        self.assertEqual(len(second["messages"]), 1)
        self.assertEqual(second["messages"][0]["event"], "status")
        self.assert_valid_schema(second["messages"][0])

    def test_high_volume_10000_folded_lines_stress(self) -> None:
        win = WindowAggregator(pid=6060, mode="cpu", window_seconds=2.0)
        lines = [
            f"uvicorn;fastapi;worker_{i % 25};compute 1"
            for i in range(10_000)
        ]

        t0 = time.perf_counter()
        added = win.add_folded_lines(lines)
        flushed = win.flush(include_status=False)
        elapsed_sec = time.perf_counter() - t0

        self.assertEqual(added, 10_000)
        self.assertEqual(flushed["total_samples"], 10_000)
        self.assertEqual(len(flushed["aggregates"]), 25)
        self.assertAlmostEqual(sum(a["percentage"] for a in flushed["aggregates"]), 100.0, places=1)
        self.assertLess(elapsed_sec, 2.0)

        for agg in flushed["aggregates"]:
            self.assert_valid_schema(agg)

    def test_resource_tracker_captures_memory_and_cpu_spikes(self) -> None:
        with ResourceTracker() as tracker:
            # Simulate distinct memory allocations + CPU work.
            retained = [bytearray(1024) for _ in range(1500)]
            checksum = sum(i * i for i in range(25_000))
            self.assertGreater(checksum, 0)
            self.assertEqual(len(retained), 1500)

        metrics = tracker.metrics
        self.assertIsNotNone(metrics)
        assert metrics is not None
        self.assertGreater(metrics["wall_time_ms"], 0.0)
        self.assertGreaterEqual(metrics["cpu_time_ms"], 0.0)
        self.assertGreater(metrics["peak_memory_mb"], 0.5)
        self.assertGreater(metrics["memory_delta_mb"], 0.0)

        analyzer = PerformanceAnalyzer()
        report = analyzer.analyze(
            aggregates=[],
            blocker_alerts=[],
            resource_metrics=metrics,
        )
        self.assertIn("resource_metrics", report)
        self.assertEqual(report["resource_metrics"]["peak_memory_mb"], metrics["peak_memory_mb"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
