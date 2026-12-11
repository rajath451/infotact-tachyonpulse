"""Tests for HangSnapshotDumper and unified ProfilerSession controller."""

from __future__ import annotations

import asyncio
from datetime import datetime
import json
from pathlib import Path
import tempfile
import time
import unittest

import jsonschema

from aggregator.profiler_session import ProfilerSession
from sampler.hang_snapshot import HangSnapshotDumper

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


def _load_schema() -> dict:
    with SCHEMA_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


class TestHangSnapshotAndSession(unittest.IsolatedAsyncioTestCase):
    """Validates health-check hang dumps and end-to-end ProfilerSession orchestration."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.validator = jsonschema.Draft202012Validator(_load_schema())

    def assert_valid_schema(self, payload: dict) -> None:
        self.validator.validate(payload)
        datetime.fromisoformat(payload["timestamp"].replace("Z", "+00:00"))

    async def test_hang_snapshot_captures_timeout_and_saves_json(self) -> None:
        dumper = HangSnapshotDumper(pid=8080)

        async def fast_health() -> bool:
            return True

        ok_result = await dumper.check_health_and_capture(fast_health, timeout_sec=0.2)
        self.assertTrue(ok_result["healthy"])
        self.assertIsNone(ok_result["snapshot"])

        never_returns = asyncio.Event()

        async def hanging_health() -> None:
            await never_returns.wait()

        with tempfile.TemporaryDirectory() as tmp_dir:
            hang_result = await dumper.check_health_and_capture(
                hanging_health,
                timeout_sec=0.05,
                output_dir=tmp_dir,
            )

            self.assertFalse(hang_result["healthy"])
            self.assertIn("health_check_timeout", hang_result["reason"])
            saved_path = Path(hang_result["saved_path"])
            self.assertTrue(saved_path.exists())

            loaded = json.loads(saved_path.read_text(encoding="utf-8"))
            self.assertEqual(loaded["type"], "hang_snapshot")
            self.assertEqual(loaded["pid"], 8080)
            self.assertGreaterEqual(loaded["thread_count"], 1)
            self.assertGreaterEqual(loaded["async_task_count"], 1)
            self.assertTrue(
                any(
                    any("hanging_health" in frame for frame in task["frames"])
                    for task in loaded["async_tasks"]
                )
            )

    async def test_profiler_session_orchestrates_live_blocker_and_external_lines(self) -> None:
        session = ProfilerSession(
            pid=9090,
            mode="wall",
            threshold_ms=20.0,
            critical_ms=50.0,
            window_seconds=2.0,
        )
        session.start(track_resources=True)

        entered = asyncio.Event()
        release = asyncio.Event()

        async def db_wait() -> None:
            entered.set()
            await release.wait()

        async def order_route() -> None:
            await db_wait()

        async def slow_55ms_route() -> None:
            time.sleep(0.055)

        try:
            task = asyncio.create_task(order_route(), name="order_route_task")
            await entered.wait()
            live_samples = session.capture_async_snapshot()
            self.assertGreaterEqual(len(live_samples), 1)
            release.set()
            await task

            # Ingest external folded lines matching Aditi's attacher output format.
            added = session.ingest_folded_lines(
                [
                    "uvicorn;app;stress_cpu;prime_sieve 12",
                    "uvicorn;app;stress_memory;alloc_chunks 8",
                ]
            )
            self.assertEqual(added, 2)

            await slow_55ms_route()
            _buf = [bytearray(1024) for _ in range(800)]
            self.assertEqual(len(_buf), 800)
        finally:
            result = session.stop(baseline_duration_sec=10.0, profiled_duration_sec=10.1)

        self.assertGreaterEqual(len(result["alerts"]), 1)
        self.assertTrue(any("slow_55ms_route" in a["coroutine"] for a in result["alerts"]))
        self.assertIsNotNone(result["resource_metrics"])
        assert result["resource_metrics"] is not None
        self.assertGreater(result["resource_metrics"]["peak_memory_mb"], 0.4)

        report = result["report"]
        self.assertTrue(report["overhead"]["within_budget"])
        self.assertGreaterEqual(report["total_samples"], 20)

        for agg in result["aggregates"]:
            self.assert_valid_schema(agg)
        for alert in result["alerts"]:
            self.assert_valid_schema(alert)
        for msg in result["messages"]:
            self.assert_valid_schema(msg)


if __name__ == "__main__":
    unittest.main(verbosity=2)
