"""Automated tests for the TachyonPulse Simulator Day 2 health endpoint."""

import unittest

from fastapi.routing import APIRoute

from simulator.main import SERVICE_NAME, app, health_check, lifespan


class SimulatorHealthTests(unittest.IsolatedAsyncioTestCase):
    """Verify FastAPI metadata, /health endpoint, and worker lifespan."""

    def test_app_metadata_and_health_route(self) -> None:
        """Confirm application title and GET /health route registration."""
        self.assertEqual(app.title, SERVICE_NAME)
        health_routes = [
            route
            for route in app.routes
            if isinstance(route, APIRoute) and route.path == "/health"
        ]
        self.assertEqual(len(health_routes), 1)
        self.assertIn("GET", health_routes[0].methods)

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
