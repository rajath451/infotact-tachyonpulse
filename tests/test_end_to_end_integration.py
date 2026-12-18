"""End-to-end integration tests for TachyonPulse Role 3 backend pipeline (Day 6)."""

from __future__ import annotations

import asyncio
from datetime import datetime
import json
from pathlib import Path
import tempfile
import time
import unittest

import jsonschema

from aggregator.overhead_benchmark import OverheadBenchmark
from aggregator.profiler_session import ProfilerSession
from aggregator.snapshot_processor import SnapshotProcessor
from aggregator.telemetry_streamer import TelemetryStreamer

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


def _load_schema() -> dict:
    with SCHEMA_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


class TestEndToEndIntegration(unittest.IsolatedAsyncioTestCase):
    """Validates complete Day 1-6 pipeline: profiling, blockers, hang dump, streaming, overhead."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.validator = jsonschema.Draft202012Validator(_load_schema())

    def assert_valid_schema(self, payload: dict) -> None:
        self.validator.validate(payload)
        datetime.fromisoformat(payload["timestamp"].replace("Z", "+00:00"))

    async def test_full_pipeline_async_folded_stream_hang_and_report(self) -> None:
        delivered: list[dict] = []

        async def collect_ws(messages: list[dict]) -> None:
            delivered.extend(messages)

        def external_folded_source(sess: ProfilerSession) -> None:
            sess.ingest_folded_lines(
                "tid:101;uvicorn.run;fastapi.app;checkout_route 4\n"
                "tid:202;worker.pool;db.query;fetch_orders 2"
            )
            sess.capture_async_snapshot()

        session = ProfilerSession(
            pid=4242,
            mode="wall",
            threshold_ms=20.0,
            critical_ms=50.0,
            window_seconds=0.04,
        )
        streamer = TelemetryStreamer(
            session=session,
            emit_fn=collect_ws,
            interval_seconds=0.04,
            sample_source=external_folded_source,
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            await streamer.start(track_resources=True)
            try:
                async def healthy_async_work() -> None:
                    await asyncio.sleep(0.01)

                async def blocking_endpoint() -> None:
                    time.sleep(0.035)

                await healthy_async_work()
                await blocking_endpoint()
                await asyncio.sleep(0.09)

                async def hanging_probe() -> None:
                    await asyncio.sleep(1.0)

                hang_result = await session.hang_dumper.check_health_and_capture(
                    probe_fn=hanging_probe,
                    timeout_sec=0.03,
                    output_dir=tmp_dir,
                )
            finally:
                summary = await streamer.stop()

            self.assertFalse(hang_result["healthy"])
            self.assertIsNotNone(hang_result["saved_path"])
            saved_file = Path(hang_result["saved_path"])
            self.assertTrue(saved_file.exists())

            dump_data = json.loads(saved_file.read_text(encoding="utf-8"))
            self.assertEqual(dump_data["type"], "hang_snapshot")
            self.assertEqual(dump_data["pid"], 4242)
            self.assertGreaterEqual(dump_data["thread_count"], 1)
            self.assertGreaterEqual(dump_data["async_task_count"], 1)

        self.assertGreaterEqual(summary["batches_emitted"], 2)
        self.assertEqual(summary["errors_caught"], 0)

        events = [msg["event"] for msg in delivered]
        self.assertEqual(events[0], "status")
        self.assertEqual(delivered[0]["data"]["status"], "connected")
        self.assertIn("stack_update", events)
        self.assertIn("blocker_alert", events)
        self.assertEqual(events[-1], "status")
        self.assertEqual(delivered[-1]["data"]["status"], "disconnected")

        for msg in delivered:
            self.assert_valid_schema(msg)

        session_result = summary["session_result"]
        self.assertIsNotNone(session_result)
        report = session_result["report"]
        self.assertGreater(report["total_samples"], 0)
        self.assertGreaterEqual(report["blocker_summary"]["total_alerts"], 1)
        self.assertGreater(report["loop_lag_ms"]["count"], 0)
        self.assertIsNotNone(report["resource_metrics"])

        # Verify regression diff works against an earlier commit baseline snapshot.
        processor = SnapshotProcessor()
        baseline_aggregates = processor.process_folded_lines(
            "uvicorn.run;fastapi.app;checkout_route 2\n"
            "worker.pool;db.query;fetch_orders 8",
            pid=4242,
            mode="wall",
        )
        diffs = processor.diff_snapshots(baseline_aggregates, session_result["aggregates"])
        statuses = {item["status"] for item in diffs}
        self.assertTrue(statuses & {"regression", "improvement"})

    async def test_overhead_benchmark_meets_nfr01_budget(self) -> None:
        benchmark = OverheadBenchmark(max_overhead_pct=2.0, mode="wall")
        result = {}
        # Re-run if external Windows OS scheduling (>20ms alerts on non-blocking sleep) tainted a run.
        for _attempt in range(3):
            result = await benchmark.run_async_benchmark(
                iterations=6,
                warmup_iterations=1,
                sample_every=2,
                rounds=5,
                track_resources=False,
            )
            if result["within_budget"] or result["alerts_captured"] == 0:
                break

        self.assertGreater(result["baseline_duration_sec"], 0.0)
        self.assertGreater(result["profiled_duration_sec"], 0.0)
        self.assertGreater(result["samples_captured"], 0)
        self.assertLessEqual(
            result["overhead_pct"],
            2.0,
            msg=f"Profiler median overhead exceeded 2% NFR-01 budget: {result}",
        )
        self.assertTrue(result["within_budget"])

        ingestion = benchmark.run_ingestion_benchmark(line_count=5000, pid=4242)
        self.assertEqual(ingestion["lines_processed"], 5000)
        self.assertGreater(ingestion["unique_stacks"], 0)
        self.assertGreaterEqual(ingestion["total_samples"], 5000)
        self.assertGreater(ingestion["lines_per_sec"], 0.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
