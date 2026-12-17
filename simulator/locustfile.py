"""Locust load-testing script for the TachyonPulse FastAPI workload simulator."""

from typing import Any

from locust import HttpUser, between, task


def _validate_json_response(
    response: Any,
    expected_status: int,
    expected_fields: dict[str, Any],
    required_keys: tuple[str, ...] = (),
) -> None:
    """Validate HTTP status, JSON structure, and expected field values."""
    if response.status_code != expected_status:
        response.failure(
            f"Expected HTTP {expected_status}, got {response.status_code}: "
            f"{response.text[:200]}"
        )
        return

    try:
        payload = response.json()
    except ValueError as exc:
        response.failure(f"Invalid JSON response: {exc}")
        return

    if not isinstance(payload, dict):
        response.failure(f"Expected JSON object, got {type(payload).__name__}")
        return

    for key in required_keys:
        if key not in payload:
            response.failure(f"Missing required field '{key}' in response: {payload}")
            return

    for key, expected_value in expected_fields.items():
        actual_value = payload.get(key)
        if actual_value != expected_value:
            response.failure(
                f"Field '{key}' mismatch: expected {expected_value!r}, "
                f"got {actual_value!r}"
            )
            return

    response.success()


class SimulatorUser(HttpUser):
    """Simulated client exercising all TachyonPulse simulator REST endpoints."""

    wait_time = between(1.0, 3.0)

    @task(4)
    def check_health(self) -> None:
        """Verify GET /health returns healthy simulator metadata."""
        with self.client.get(
            "/health",
            name="GET /health",
            catch_response=True,
        ) as response:
            _validate_json_response(
                response,
                expected_status=200,
                expected_fields={
                    "status": "healthy",
                    "service": "TachyonPulse Simulator",
                },
            )

    @task(2)
    def trigger_cpu_stress(self) -> None:
        """Verify POST /stress/cpu executes a short bounded CPU spike."""
        with self.client.post(
            "/stress/cpu",
            json={"duration_seconds": 0.15},
            name="POST /stress/cpu",
            catch_response=True,
        ) as response:
            _validate_json_response(
                response,
                expected_status=200,
                expected_fields={
                    "status": "completed",
                    "workload_type": "cpu_spike",
                },
                required_keys=("actual_duration_seconds", "pid", "message"),
            )

    @task(2)
    def trigger_memory_stress(self) -> None:
        """Verify POST /stress/memory allocates and releases 4 MB safely."""
        with self.client.post(
            "/stress/memory",
            json={"size_mb": 4, "retention_seconds": 0.15},
            name="POST /stress/memory",
            catch_response=True,
        ) as response:
            _validate_json_response(
                response,
                expected_status=200,
                expected_fields={
                    "status": "completed",
                    "workload_type": "memory_growth",
                    "allocated_mb": 4,
                },
                required_keys=("retention_seconds", "pid", "message"),
            )

    @task(2)
    def trigger_event_loop_blocker(self) -> None:
        """Verify POST /stress/block executes the fixed 50ms blocker."""
        with self.client.post(
            "/stress/block",
            name="POST /stress/block",
            catch_response=True,
        ) as response:
            _validate_json_response(
                response,
                expected_status=200,
                expected_fields={
                    "status": "completed",
                    "workload_type": "event_loop_blocker",
                    "configured_blocking_ms": 50.0,
                },
                required_keys=("measured_duration_ms", "pid", "message"),
            )

    @task(1)
    def trigger_timeout_simulation(self) -> None:
        """Verify POST /stress/timeout returns HTTP 504 with safe cancellation."""
        with self.client.post(
            "/stress/timeout",
            json={"timeout_seconds": 0.05, "operation_seconds": 0.15},
            name="POST /stress/timeout",
            catch_response=True,
        ) as response:
            _validate_json_response(
                response,
                expected_status=504,
                expected_fields={
                    "status": "timed_out",
                    "workload_type": "async_timeout",
                    "task_cancelled": True,
                },
                required_keys=("measured_duration_ms", "pid", "message"),
            )
