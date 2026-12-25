"""FastAPI application and async worker foundation for the TachyonPulse Simulator."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI

from simulator.routes.blockers import router as blockers_router
from simulator.routes.regression import router as regression_router
from simulator.routes.stress import router as stress_router
from simulator.telemetry_bridge import live_bridge, router as telemetry_router
from simulator.ws_mock_server import router as ws_router, ws_manager
from simulator.ws_server import profile_manager, router as ws_profile_router

logger = logging.getLogger(__name__)

SERVICE_NAME = "TachyonPulse Simulator"
APP_VERSION = "0.1.0"


class AsyncWorkerManager:
    """Lightweight lifecycle-managed asyncio background worker foundation.

    Current purpose:
        Provides an idle, non-blocking background task managed alongside the
        FastAPI application lifespan so startup and shutdown hooks are cleanly
        exercised without orphaned tasks or unnecessary external brokers.

    Future extension points:
        - Registering periodic background telemetry or heartbeat tasks.
        - Dispatching controlled async workload coroutines via an internal
          ``asyncio.Queue``.
        - Coordinating graceful cancellation of simulated background jobs.
    """

    def __init__(self, poll_interval_seconds: float = 5.0) -> None:
        """Initialize the worker manager with a cooperative stop event."""
        self._poll_interval_seconds = poll_interval_seconds
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    @property
    def is_running(self) -> bool:
        """Return True if the background worker task is currently active."""
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        """Start the background worker task if it is not already running."""
        if self.is_running:
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(
            self._run_loop(),
            name="tachyonpulse-simulator-worker",
        )
        logger.info("Simulator async worker started.")

    async def stop(self) -> None:
        """Signal the worker to stop and wait for clean task completion."""
        if self._task is None:
            return

        self._stop_event.set()
        try:
            await asyncio.wait_for(self._task, timeout=2.0)
        except asyncio.TimeoutError:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        except asyncio.CancelledError:
            pass
        finally:
            self._task = None
            logger.info("Simulator async worker stopped.")

    async def _run_loop(self) -> None:
        """Cooperative idle loop that yields control to the event loop."""
        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=self._poll_interval_seconds,
                )
            except asyncio.TimeoutError:
                # Idle tick; future background tasks can be scheduled here.
                continue


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage FastAPI startup and shutdown for the simulator worker."""
    worker_manager = AsyncWorkerManager()
    app.state.worker_manager = worker_manager
    await worker_manager.start()
    try:
        yield
    finally:
        await profile_manager.shutdown()
        await live_bridge.shutdown()
        await ws_manager.shutdown()
        await worker_manager.stop()


app = FastAPI(
    title=SERVICE_NAME,
    description=(
        "Target workload simulator for TachyonPulse profiling, "
        "stack sampling, and event-loop observability."
    ),
    version=APP_VERSION,
    lifespan=lifespan,
)
app.include_router(stress_router)
app.include_router(blockers_router)
app.include_router(regression_router)
app.include_router(telemetry_router)
app.include_router(ws_router)
app.include_router(ws_profile_router)
live_bridge.register_broadcaster(profile_manager.broadcaster)


@app.get("/health", tags=["Health"])
async def health_check() -> dict[str, str]:
    """Return service health status for readiness and liveness checks."""
    return {
        "status": "healthy",
        "service": SERVICE_NAME,
    }
