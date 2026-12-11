"""Tests for TelemetryStreamer fault tolerance and multi-thread/mode SnapshotProcessor."""

from __future__ import annotations

import asyncio
from datetime import datetime
import json
from pathlib import Path
import time
import unittest

import jsonschema

from aggregator.profiler_session import ProfilerSession
from aggregator.snapshot_processor import SnapshotProcessor
from aggregator.telemetry_streamer import TelemetryStreamer

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


def _load_schema() -> dict:
    with SCHEMA_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


class TestTelemetryStreamerAndThreads(unittest.IsolatedAsyncioTestCase):
    """Validates periodic streaming, NFR-03 fault tolerance, and tid/mode parsing."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.validator = jsonschema.Draft202012Validator(_load_schema())

    def assert_valid_schema(self, payload: dict) -> None:
        self.validator.validate(payload)
        datetime.fromisoformat(payload["timestamp"].replace("Z", "+00:00"))

    async def test_streamer_emits_periodic_schema_valid_batches(self) -> None:
        delivered: list[dict] = []

        async def emit(messages: list[dict]) -> None:
            delivered.extend(messages)

        def source(sess: ProfilerSession) -> None:
            sess.ingest_folded_lines("tid:9548;uvicorn;app;browse 4")

        session = ProfilerSession(pid=7171, mode="wall", window_seconds=0.04)
        streamer = TelemetryStreamer(
            session=session,
            emit_fn=emit,
            interval_seconds=0.04,
            sample_source=source,
        )

        await streamer.start(track_resources=False)
        try:
            async def slow_step() -> None:
                time.sleep(0.03)

            await slow_step()
            await asyncio.sleep(0.11)
        finally:
            summary = await streamer.stop()

        self.assertGreaterEqual(summary["batches_emitted"], 2)
        self.assertEqual(summary["errors_caught"], 0)

        events = [msg["event"] for msg in delivered]
        self.assertEqual(events[0], "status")
        self.assertEqual(delivered[0]["data"]["status"], "connected")
        self.assertIn("stack_update", events)
        self.assertIn("blocker_alert", events)
        self.assertEqual(delivered[-1]["event"], "status")
        self.assertEqual(delivered[-1]["data"]["status"], "disconnected")

        for msg in delivered:
            self.assert_valid_schema(msg)

    async def test_streamer_handles_target_and_transport_errors_gracefully(self) -> None:
        delivered: list[dict] = []

        def flaky_source(_sess: ProfilerSession) -> None:
            raise ProcessLookupError("Target PID exited")

        session = ProfilerSession(pid=8181, mode="cpu", window_seconds=0.05)
        streamer = TelemetryStreamer(
            session=session,
            emit_fn=delivered.extend,
            interval_seconds=0.05,
            sample_source=flaky_source,
        )
        res = await streamer.emit_once()
        self.assertFalse(res["emitted"])
        self.assertEqual(streamer.errors_caught, 1)
        self.assertIn("ProcessLookupError", streamer.last_error or "")
        self.assertEqual(delivered[-1]["event"], "status")
        self.assertEqual(delivered[-1]["data"]["status"], "error")
        self.assert_valid_schema(delivered[-1])

        def broken_emit(_msgs: list[dict]) -> None:
            raise ConnectionError("WebSocket closed")

        broken_streamer = TelemetryStreamer(
            session=ProfilerSession(pid=8282, mode="wall"),
            emit_fn=broken_emit,
            interval_seconds=0.05,
        )
        broken_res = await broken_streamer.emit_once()
        self.assertFalse(broken_res["emitted"])
        self.assertEqual(broken_streamer.errors_caught, 1)

    def test_multithread_tid_parsing_and_mode_filtering(self) -> None:
        processor = SnapshotProcessor()
        raw_lines = """
        tid:9548;uvicorn;app;slow_card 15
        tid:1024;worker;db_query 5
        """
        wall_samples = processor.parse_folded_lines(raw_lines, pid=3030, mode="wall")
        self.assertEqual(len(wall_samples), 2)
        self.assertEqual(wall_samples[0]["thread_id"], 9548)
        self.assertEqual(wall_samples[0]["frames"], ["uvicorn", "app", "slow_card"])
        self.assertEqual(wall_samples[1]["thread_id"], 1024)

        for sample in wall_samples:
            self.assert_valid_schema(sample)

        thread_summary = processor.summarize_threads(wall_samples)
        self.assertEqual(len(thread_summary), 2)
        self.assertEqual(thread_summary[0]["thread_id"], 9548)
        self.assertAlmostEqual(thread_summary[0]["percentage"], 75.0, places=2)
        self.assertAlmostEqual(thread_summary[1]["percentage"], 25.0, places=2)

        cpu_samples = processor.parse_folded_lines("uvicorn;compute 4", pid=3030, mode="cpu")
        mixed = wall_samples + cpu_samples
        self.assertEqual(len(processor.filter_by_mode(mixed, "wall")), 2)
        self.assertEqual(len(processor.filter_by_mode(mixed, "cpu")), 1)
        self.assertEqual(len(processor.filter_by_mode(mixed, "gil")), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
