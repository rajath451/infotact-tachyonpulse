"""Automated tests for Day 4 event-loop blocker and timeout simulation routes."""

import asyncio
import json
import os
import unittest

from fastapi.testclient import TestClient
from pydantic import ValidationError

from simulator.main import app, health_check
from simulator.routes.blockers import (
    FIXED_BLOCK_DURATION_MS,
    MAX_OPERATION_SECONDS,
    MAX_TIMEOUT_SECONDS,
    TimeoutSimulationRequest,
    trigger_event_loop_blocker,
    trigger_timeout_simulation,
)


class SimulatorBlockerTests(unittest.IsolatedAsyncioTestCase):
    """Verify /stress/block, /stress/timeout, bounds, and task cleanup."""

    def test_all_expected_routes_registered(self) -> None:
        """Confirm Day 2, Day 3, and Day 4 routes respond via TestClient."""
        with TestClient(app) as client:
            self.assertEqual(client.get("/health").status_code, 200)
            self.assertEqual(
                client.post("/stress/cpu", json={"duration_seconds": 0.05}).status_code,
                200,
            )
            self.assertEqual(
                client.post(
                    "/stress/memory",
                    json={"size_mb": 1, "retention_seconds": 0.05},
                ).status_code,
                200,
            )
            self.assertEqual(client.post("/stress/block").status_code, 200)
            self.assertEqual(
                client.post(
                    "/stress/timeout",
                    json={"timeout_seconds": 0.02, "operation_seconds": 0.08},
                ).status_code,
                504,
            )

    def test_timeout_request_validation_bounds(self) -> None:
        """Confirm invalid and excessive timeout/operation durations are rejected."""
        with self.assertRaises(ValidationError):
            TimeoutSimulationRequest(timeout_seconds=0.0)
        with self.assertRaises(ValidationError):
            TimeoutSimulationRequest(timeout_seconds=MAX_TIMEOUT_SECONDS + 0.1)
        with self.assertRaises(ValidationError):
            TimeoutSimulationRequest(operation_seconds=-0.5)
        with self.assertRaises(ValidationError):
            TimeoutSimulationRequest(operation_seconds=MAX_OPERATION_SECONDS + 0.1)

    async def test_event_loop_blocker_measures_50ms(self) -> None:
        """Confirm /stress/block runs the fixed 50ms synchronous blocker."""
        result = await trigger_event_loop_blocker()
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.workload_type, "event_loop_blocker")
        self.assertEqual(result.pid, os.getpid())
        self.assertEqual(result.configured_blocking_ms, FIXED_BLOCK_DURATION_MS)
        # Allow minor OS timer jitter while confirming ~50ms blocking occurred.
        self.assertGreaterEqual(result.measured_duration_ms, 45.0)
        self.assertIn("50ms", result.message)

    async def test_timeout_simulation_cancels_task_and_stays_healthy(self) -> None:
        """Confirm /stress/timeout returns 504, cleans up tasks, and app stays healthy."""
        response = await trigger_timeout_simulation(
            TimeoutSimulationRequest(timeout_seconds=0.05, operation_seconds=0.25)
        )
        self.assertEqual(response.status_code, 504)
        payload = json.loads(response.body.decode("utf-8"))
        self.assertEqual(payload["status"], "timed_out")
        self.assertEqual(payload["workload_type"], "async_timeout")
        self.assertEqual(payload["pid"], os.getpid())
        self.assertTrue(payload["task_cancelled"])

        # Ensure no orphaned simulation tasks remain in the event loop.
        await asyncio.sleep(0)
        leftover = [
            task
            for task in asyncio.all_tasks()
            if task.get_name() == "tachyonpulse-timeout-sim" and not task.done()
        ]
        self.assertEqual(leftover, [])

        # Confirm server health endpoint remains operational after timeout.
        health = await health_check()
        self.assertEqual(health["status"], "healthy")

    async def test_timeout_simulation_completes_within_limit(self) -> None:
        """Confirm /stress/timeout returns 200 when operation finishes before timeout."""
        response = await trigger_timeout_simulation(
            TimeoutSimulationRequest(timeout_seconds=0.25, operation_seconds=0.05)
        )
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.body.decode("utf-8"))
        self.assertEqual(payload["status"], "completed")
        self.assertFalse(payload["task_cancelled"])


if __name__ == "__main__":
    unittest.main()
