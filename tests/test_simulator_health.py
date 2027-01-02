"""Automated tests for the TachyonPulse Simulator Day 2 health endpoint."""

import unittest

from fastapi.testclient import TestClient

from simulator.main import SERVICE_NAME, app, health_check, lifespan


class SimulatorHealthTests(unittest.IsolatedAsyncioTestCase):
    """Verify FastAPI metadata, /health endpoint, and worker lifespan."""

    def test_app_metadata_and_health_route(self) -> None:
        """Confirm application title and GET /health HTTP response via TestClient."""
        self.assertEqual(app.title, SERVICE_NAME)
        with TestClient(app) as client:
            resp = client.get("/health")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(
                resp.json(),
                {"status": "healthy", "service": SERVICE_NAME},
            )

    async def test_health_endpoint_response(self) -> None:
        """Confirm /health returns the expected healthy payload."""
        response = await health_check()
        self.assertEqual(
            response,
            {
                "status": "healthy",
                "service": SERVICE_NAME,
            },
        )

    async def test_lifespan_starts_and_stops_worker_cleanly(self) -> None:
        """Confirm async worker starts on entry and leaves no orphaned task on exit."""
        async with lifespan(app):
            worker_manager = app.state.worker_manager
            self.assertTrue(worker_manager.is_running)

        self.assertFalse(app.state.worker_manager.is_running)


if __name__ == "__main__":
    unittest.main()
