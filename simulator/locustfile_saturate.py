"""Zero-wait saturation Locust user targeting /health for throughput overhead testing."""

from locust import HttpUser, constant, task


class Saturate(HttpUser):
    """Issues back-to-back GET /health requests with zero client think time."""

    wait_time = constant(0)

    @task
    def health(self) -> None:
        """Exercise FastAPI + asyncio + CoroBlockerHook throughput at saturation."""
        self.client.get("/health")
