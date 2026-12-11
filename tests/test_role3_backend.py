"""Tests for Role 3 (Backend / Performance Developer) Day-1 modules."""

from __future__ import annotations

import asyncio
from datetime import datetime
import json
from pathlib import Path
import time
import unittest

import jsonschema

from aggregator.performance_analyzer import PerformanceAnalyzer
from aggregator.snapshot_processor import SnapshotProcessor, fold_frames
from sampler.async_profiler import AsyncStackProfiler
from sampler.blocker_detector import EventLoopBlockerDetector

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


def _load_schema() -> dict:
    with SCHEMA_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


class _SchemaTestMixin:
    """Shared JSON Schema validation helper for TachyonPulse tests."""

    schema: dict
    validator: jsonschema.Draft202012Validator

    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = _load_schema()
        cls.validator = jsonschema.Draft202012Validator(cls.schema)

    def assert_valid_schema(self, payload: dict) -> None:
        """Assert payload validates against docs/schema.json and ISO 8601 timestamp."""
        self.validator.validate(payload)
        datetime.fromisoformat(payload["timestamp"].replace("Z", "+00:00"))


class TestRole3AsyncLive(_SchemaTestMixin, unittest.IsolatedAsyncioTestCase):
    """Live asyncio tests for stack profiling and event-loop blocker detection."""

    async def test_async_profiler_captures_outer_to_inner_frames(self) -> None:
        profiler = AsyncStackProfiler(mode="wall", interval_ms=5.0)
        entered_inner = asyncio.Event()
        release_inner = asyncio.Event()

        async def inner_step() -> None:
            entered_inner.set()
            await release_inner.wait()

        async def outer_route() -> None:
            await inner_step()

        task = asyncio.create_task(outer_route(), name="outer_route_task")
        await entered_inner.wait()
        samples = profiler.sample_once()
        release_inner.set()
        await task

        self.assertGreaterEqual(len(samples), 1)
        for sample in samples:
            self.assertEqual(sample["type"], "folded_stack")
            self.assert_valid_schema(sample)

        route_samples = [
            s for s in samples if any("outer_route" in frame for frame in s["frames"])
        ]
        self.assertGreaterEqual(len(route_samples), 1)
        frames = route_samples[0]["frames"]
        outer_idx = next(i for i, f in enumerate(frames) if "outer_route" in f)
        inner_idx = next(i for i, f in enumerate(frames) if "inner_step" in f)
        self.assertLess(outer_idx, inner_idx)

    async def test_blocker_detector_catches_sync_sleep_in_async_task(self) -> None:
        detector = EventLoopBlockerDetector(
            threshold_ms=20.0,
            critical_ms=50.0,
            probe_interval_ms=5.0,
        )
        detector.start()
        try:
            async def blocking_endpoint() -> None:
                # Intentional blocking synchronous call inside an async coroutine.
                time.sleep(0.065)

            await asyncio.sleep(0.01)
            await blocking_endpoint()
            await asyncio.sleep(0.015)
        finally:
            alerts = await detector.stop()

        self.assertGreaterEqual(len(alerts), 1)
        alert = alerts[0]
        self.assertEqual(alert["type"], "blocker_alert")
        self.assertGreater(alert["duration_ms"], 20.0)
        self.assertEqual(alert["severity"], "critical")
        self.assertIn("blocking_endpoint", alert["coroutine"])
        self.assert_valid_schema(alert)

        ws_msg = detector.to_websocket_message(alert)
        self.assert_valid_schema(ws_msg)


class TestRole3CoreSync(_SchemaTestMixin, unittest.TestCase):
    """Synchronous unit and schema tests for blocker alerts, snapshots, and analysis."""

    def test_blocker_threshold_warning_and_ignore(self) -> None:
        detector = EventLoopBlockerDetector(pid=1234, threshold_ms=20.0, critical_ms=50.0)
        self.assertIsNone(detector.record_block("fast_handler", 5.2))
        warn = detector.record_block("medium_handler", 32.5)
        self.assertIsNotNone(warn)
        assert warn is not None
        self.assertEqual(warn["severity"], "warning")
        self.assert_valid_schema(warn)

    def test_snapshot_aggregation_and_differential_analysis(self) -> None:
        profiler = AsyncStackProfiler(pid=4321, mode="cpu")
        processor = SnapshotProcessor()

        baseline_samples = [
            profiler.build_folded_stack(["main", "router", "fast_json"], sample_count=8),
            profiler.build_folded_stack(["main", "router", "db_query"], sample_count=2),
        ]
        target_samples = [
            profiler.build_folded_stack(["main", "router", "fast_json"], sample_count=4),
            profiler.build_folded_stack(["main", "router", "db_query"], sample_count=6),
        ]

        baseline_agg = processor.process_samples(baseline_samples)
        target_agg = processor.process_samples(target_samples)

        self.assertEqual(len(baseline_agg), 2)
        self.assertAlmostEqual(sum(a["percentage"] for a in baseline_agg), 100.0, places=2)
        for agg in baseline_agg + target_agg:
            self.assert_valid_schema(agg)
            self.assert_valid_schema(processor.to_websocket_message(agg))

        self.assertEqual(fold_frames(["a", "b"]), "a;b")
        diffs = processor.diff_snapshots(baseline_agg, target_agg)
        db_diff = next(d for d in diffs if "db_query" in d["stack"])
        self.assertEqual(db_diff["status"], "regression")
        self.assertAlmostEqual(db_diff["delta_pct"], 40.0, places=2)

    def test_performance_analyzer_report_and_overhead(self) -> None:
        profiler = AsyncStackProfiler(pid=999, mode="wall")
        processor = SnapshotProcessor()
        detector = EventLoopBlockerDetector(pid=999, threshold_ms=20.0, critical_ms=50.0)
        analyzer = PerformanceAnalyzer()

        samples = [
            profiler.build_folded_stack(["app", "handler", "compute"], sample_count=7),
            profiler.build_folded_stack(["app", "health"], sample_count=3),
        ]
        aggregates = processor.process_samples(samples)
        detector.record_block("app:handler", 2.5)
        alert = detector.record_block("app:blocking_io", 62.0)
        assert alert is not None

        overhead_ok = analyzer.measure_overhead(baseline_duration_sec=10.0, profiled_duration_sec=10.15)
        self.assertTrue(overhead_ok["within_budget"])
        self.assertAlmostEqual(overhead_ok["overhead_pct"], 1.5, places=3)

        overhead_high = analyzer.measure_overhead(baseline_duration_sec=10.0, profiled_duration_sec=10.5)
        self.assertFalse(overhead_high["within_budget"])

        report = analyzer.analyze(
            aggregates=aggregates,
            blocker_alerts=detector.alerts,
            lag_samples_ms=detector.lag_samples_ms,
            overhead_result=overhead_ok,
        )
        self.assertEqual(report["total_samples"], 10)
        self.assertEqual(report["unique_stacks"], 2)
        self.assertEqual(report["blocker_summary"]["critical_count"], 1)
        self.assertEqual(report["blocker_summary"]["top_offender"], "app:blocking_io")
        self.assertEqual(report["loop_lag_ms"]["max_ms"], 62.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
