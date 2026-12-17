"""Week 2 fault-tolerance and edge-case tests for Member 2 (NFR-03)."""

from __future__ import annotations

import asyncio
import time
import unittest

from aggregator.profiler_session import ProfilerSession
from aggregator.telemetry_streamer import TelemetryStreamer
from sampler.blocker_detector import EventLoopBlockerDetector
from sampler.blocker_hook import CoroBlockerHook

try:
    import tachyonpulse_aggregator as rust_agg
except ImportError:  # pragma: no cover - optional when native Rust extension is not built
    rust_agg = None


class TestWeek2FaultTolerance(unittest.IsolatedAsyncioTestCase):
    """Validates NFR-03 resilience across exceptions, cancellations, restarts, and disconnects."""

    async def test_coro_hook_handles_exception_unwind_and_cancellation(self) -> None:
        with CoroBlockerHook(pid=5151, threshold_ms=20.0, critical_ms=50.0) as hook:
            async def failing_coro() -> None:
                time.sleep(0.03)
                raise RuntimeError("Simulated database disconnect")

            async def cancellable_coro() -> None:
                await asyncio.sleep(1.0)

            with self.assertRaises(RuntimeError):
                await failing_coro()

            task = asyncio.create_task(cancellable_coro())
            await asyncio.sleep(0.01)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

            # Normal fast coroutine afterwards should remain clean and uncorrupted.
            async def clean_coro() -> int:
                await asyncio.sleep(0.005)
                return 42

            self.assertEqual(await clean_coro(), 42)

        # Hook must still record the 30ms stall before the exception without crashing or leaking stacks.
        self.assertGreaterEqual(len(hook.alerts), 1)
        self.assertTrue(any("failing_coro" in a["coroutine"] for a in hook.alerts))

    async def test_hook_and_detector_idempotent_start_stop_cycles(self) -> None:
        hook = CoroBlockerHook(pid=5252, threshold_ms=20.0, critical_ms=50.0)
        detector = EventLoopBlockerDetector(pid=5252, threshold_ms=20.0, critical_ms=50.0)

        for _ in range(2):
            hook.start()
            hook.start()  # Double start must be a safe no-op.
            detector.start()
            detector.start()
            await asyncio.sleep(0.01)
            hook.stop()
            hook.stop()  # Double stop must safely release tool ID once.
            await detector.stop()
            await detector.stop()

    async def test_telemetry_streamer_recovers_after_transient_failures(self) -> None:
        delivered: list[dict] = []
        fail_state = {"source_fail": True, "emit_fail": False}

        def dynamic_source(sess: ProfilerSession) -> None:
            if fail_state["source_fail"]:
                raise ProcessLookupError("Transient PID read timeout")
            sess.ingest_folded_lines("tid:101;uvicorn;app;checkout 5")

        def dynamic_emit(messages: list[dict]) -> None:
            if fail_state["emit_fail"]:
                raise ConnectionResetError("Transient WebSocket drop")
            delivered.extend(messages)

        session = ProfilerSession(pid=5353, mode="wall", window_seconds=0.02)
        streamer = TelemetryStreamer(
            session=session,
            emit_fn=dynamic_emit,
            interval_seconds=0.02,
            sample_source=dynamic_source,
        )

        # Tick 1: sampling source fails -> emits status="error", does not crash.
        res1 = await streamer.emit_once()
        self.assertFalse(res1["emitted"])
        self.assertEqual(streamer.errors_caught, 1)
        self.assertEqual(delivered[-1]["data"]["status"], "error")

        # Tick 2: source recovers, transport fails -> caught gracefully.
        fail_state["source_fail"] = False
        fail_state["emit_fail"] = True
        res2 = await streamer.emit_once()
        self.assertFalse(res2["emitted"])
        self.assertEqual(streamer.errors_caught, 2)

        # Tick 3: both recover -> buffered data streams cleanly.
        fail_state["emit_fail"] = False
        res3 = await streamer.emit_once()
        self.assertTrue(res3["emitted"])
        events = [m["event"] for m in res3["messages"]]
        self.assertIn("stack_update", events)

    @unittest.skipIf(rust_agg is None, "tachyonpulse_aggregator Rust extension is not installed")
    def test_rust_stack_counter_preserves_state_on_malformed_batch(self) -> None:
        counter = rust_agg.StackCounter(pid=5454, mode="wall")
        counter.add_folded_lines("uvicorn;app;home 4")
        self.assertEqual(counter.total_samples(), 4)

        with self.assertRaises(ValueError):
            counter.add_folded_lines("uvicorn;app;valid 3\nbad_line_without_count")

        # Valid initial count must remain intact when a later batch fails validation.
        self.assertEqual(counter.total_samples(), 4)
        self.assertEqual(counter.unique_stacks(), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
