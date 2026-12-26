"""Automated tests for Day 3 CPU and memory stress simulation routes."""

import asyncio
import os
import unittest

from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from simulator.main import app, health_check
from simulator.routes.stress import (
    MAX_CONCURRENT_CPU_REQUESTS,
    MAX_CPU_DURATION_SECONDS,
    MAX_MEMORY_ALLOCATION_MB,
    MAX_MEMORY_RETENTION_SECONDS,
    CpuStressRequest,
    MemoryStressRequest,
    trigger_cpu_stress,
    trigger_memory_stress,
)


class SimulatorStressTests(unittest.IsolatedAsyncioTestCase):
    """Verify stress route registration, bounds, concurrency, and payloads."""

    def test_stress_routes_registered(self) -> None:
        """Confirm /health, /stress/cpu, and /stress/memory respond via TestClient."""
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

    def test_request_validation_rejects_invalid_and_excessive_values(self) -> None:
        """Confirm Pydantic enforces lower and upper bounds on stress inputs."""
        with self.assertRaises(ValidationError):
            CpuStressRequest(duration_seconds=0.0)
        with self.assertRaises(ValidationError):
            CpuStressRequest(duration_seconds=-1.0)
        with self.assertRaises(ValidationError):
            CpuStressRequest(duration_seconds=MAX_CPU_DURATION_SECONDS + 0.1)

        with self.assertRaises(ValidationError):
            MemoryStressRequest(size_mb=0)
        with self.assertRaises(ValidationError):
            MemoryStressRequest(size_mb=MAX_MEMORY_ALLOCATION_MB + 1)
        with self.assertRaises(ValidationError):
            MemoryStressRequest(retention_seconds=0.0)
        with self.assertRaises(ValidationError):
            MemoryStressRequest(retention_seconds=MAX_MEMORY_RETENTION_SECONDS + 1.0)

    async def test_cpu_stress_and_event_loop_responsiveness(self) -> None:
        """Confirm CPU stress runs off-loop so /health remains responsive."""
        cpu_task = asyncio.create_task(
            trigger_cpu_stress(CpuStressRequest(duration_seconds=0.2))
        )
        await asyncio.sleep(0.05)
        health_response = await asyncio.wait_for(health_check(), timeout=0.2)
        self.assertEqual(health_response["status"], "healthy")

        result = await cpu_task
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.workload_type, "cpu_spike")
        self.assertEqual(result.requested_duration_seconds, 0.2)
        self.assertGreaterEqual(result.actual_duration_seconds, 0.15)
        self.assertEqual(result.pid, os.getpid())
        self.assertIn("CPU spike workload completed", result.message)

    async def test_cpu_concurrency_limit_returns_429(self) -> None:
        """Confirm exceeding MAX_CONCURRENT_CPU_REQUESTS raises HTTP 429."""
        active_tasks = [
            asyncio.create_task(
                trigger_cpu_stress(CpuStressRequest(duration_seconds=0.5))
            )
            for _ in range(MAX_CONCURRENT_CPU_REQUESTS)
        ]
        await asyncio.sleep(0.05)

        with self.assertRaises(HTTPException) as ctx:
            await trigger_cpu_stress(CpuStressRequest(duration_seconds=0.1))
        self.assertEqual(ctx.exception.status_code, 429)

        await asyncio.gather(*active_tasks)

    async def test_memory_stress_bounded_allocation_and_release(self) -> None:
        """Confirm bounded memory allocation completes and returns structured JSON."""
        result = await trigger_memory_stress(
            MemoryStressRequest(size_mb=8, retention_seconds=0.1)
        )
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.workload_type, "memory_growth")
        self.assertEqual(result.allocated_mb, 8)
        self.assertEqual(result.retention_seconds, 0.1)
        self.assertEqual(result.pid, os.getpid())
        self.assertIn("released safely", result.message)


if __name__ == "__main__":
    unittest.main()
