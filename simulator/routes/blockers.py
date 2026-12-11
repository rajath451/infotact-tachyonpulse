"""Event-loop blocker and async timeout simulation routes for local profiling.

WARNING:
    ``POST /stress/block`` intentionally executes a synchronous ``time.sleep(0.05)``
    inside an ``async def`` endpoint. This is a deliberate anti-pattern used
    for TachyonPulse local development and profiler testing—never copy this
    pattern into production code.
"""

import asyncio
import os
import time

from fastapi import APIRouter, Body, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

# Fixed 50ms synchronous blocker; clients cannot override this duration.
FIXED_BLOCK_DURATION_SECONDS = 0.05
FIXED_BLOCK_DURATION_MS = 50.0

# Strict upper bounds for deterministic, safe local timeout simulation.
MAX_TIMEOUT_SECONDS = 5.0
MAX_OPERATION_SECONDS = 10.0

router = APIRouter(prefix="/stress", tags=["Blocker & Timeout Simulation"])


class BlockerResponse(BaseModel):
    """Response payload for the intentional 50ms event-loop blocker."""

    status: str
    workload_type: str
    pid: int
    configured_blocking_ms: float
    measured_duration_ms: float
    message: str


class TimeoutSimulationRequest(BaseModel):
    """Request payload for bounded asynchronous timeout simulation."""

    timeout_seconds: float = Field(
        default=0.1,
        gt=0.0,
        le=MAX_TIMEOUT_SECONDS,
        description=(
            "Async timeout threshold in seconds "
            f"(must be > 0 and <= {MAX_TIMEOUT_SECONDS})."
        ),
    )
    operation_seconds: float = Field(
        default=0.25,
        gt=0.0,
        le=MAX_OPERATION_SECONDS,
        description=(
            "Simulated async operation duration in seconds "
            f"(must be > 0 and <= {MAX_OPERATION_SECONDS})."
        ),
    )


class TimeoutSimulationResponse(BaseModel):
    """Structured response payload for async timeout simulation."""

    status: str
    workload_type: str
    pid: int
    timeout_ms: float
    operation_ms: float
    measured_duration_ms: float
    task_cancelled: bool
    message: str


async def _simulated_async_operation(duration_seconds: float) -> None:
    """Simulate a bounded asynchronous I/O operation."""
    await asyncio.sleep(duration_seconds)


@router.post(
    "/block",
    response_model=BlockerResponse,
    status_code=status.HTTP_200_OK,
)
async def trigger_event_loop_blocker() -> BlockerResponse:
    """Intentionally block the asyncio event loop for 50ms for profiler testing.

    This endpoint is restricted to local development/testing and demonstrates
    how synchronous ``time.sleep`` inside an ``async def`` coroutine stalls the
    event loop.
    """
    start = time.perf_counter()
    # Intentional anti-pattern for TachyonPulse blocker detection (fixed 50ms).
    time.sleep(FIXED_BLOCK_DURATION_SECONDS)
    measured_ms = round((time.perf_counter() - start) * 1000.0, 2)

    return BlockerResponse(
        status="completed",
        workload_type="event_loop_blocker",
        pid=os.getpid(),
        configured_blocking_ms=FIXED_BLOCK_DURATION_MS,
        measured_duration_ms=measured_ms,
        message=(
            f"Intentional 50ms synchronous event-loop blocker completed "
            f"(measured {measured_ms:.2f}ms; local testing only)."
        ),
    )


@router.post(
    "/timeout",
    response_model=TimeoutSimulationResponse,
    responses={
        status.HTTP_504_GATEWAY_TIMEOUT: {
            "model": TimeoutSimulationResponse,
            "description": "Simulated async operation exceeded configured timeout.",
        }
    },
)
async def trigger_timeout_simulation(
    payload: TimeoutSimulationRequest = Body(default_factory=TimeoutSimulationRequest),
) -> JSONResponse:
    """Demonstrate controlled async timeout handling and safe task cancellation."""
    start = time.perf_counter()
    task = asyncio.create_task(
        _simulated_async_operation(payload.operation_seconds),
        name="tachyonpulse-timeout-sim",
    )

    try:
        await asyncio.wait_for(task, timeout=payload.timeout_seconds)
        measured_ms = round((time.perf_counter() - start) * 1000.0, 2)
        body = TimeoutSimulationResponse(
            status="completed",
            workload_type="async_timeout",
            pid=os.getpid(),
            timeout_ms=round(payload.timeout_seconds * 1000.0, 2),
            operation_ms=round(payload.operation_seconds * 1000.0, 2),
            measured_duration_ms=measured_ms,
            task_cancelled=False,
            message=(
                f"Simulated async operation completed in {measured_ms:.2f}ms "
                f"within {payload.timeout_seconds * 1000.0:.2f}ms timeout."
            ),
        )
        return JSONResponse(status_code=status.HTTP_200_OK, content=body.model_dump())
    except asyncio.TimeoutError:
        # Ensure the timed-out task is fully cancelled and awaited (no orphans).
        if not task.done():
            task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

        measured_ms = round((time.perf_counter() - start) * 1000.0, 2)
        body = TimeoutSimulationResponse(
            status="timed_out",
            workload_type="async_timeout",
            pid=os.getpid(),
            timeout_ms=round(payload.timeout_seconds * 1000.0, 2),
            operation_ms=round(payload.operation_seconds * 1000.0, 2),
            measured_duration_ms=measured_ms,
            task_cancelled=True,
            message=(
                f"Simulated async operation timed out after {measured_ms:.2f}ms "
                f"(timeout {payload.timeout_seconds * 1000.0:.2f}ms); pending task cancelled safely."
            ),
        )
        return JSONResponse(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            content=body.model_dump(),
        )
    finally:
        if not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
