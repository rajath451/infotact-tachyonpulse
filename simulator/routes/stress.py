"""Bounded CPU and memory stress simulation routes for local profiler testing."""

import asyncio
import gc
import hashlib
import logging
import os
import time

from fastapi import APIRouter, Body, HTTPException, status
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# Strict safety bounds for local development and profiler testing.
MAX_CPU_DURATION_SECONDS = 10.0
MAX_CONCURRENT_CPU_REQUESTS = 2

MAX_MEMORY_ALLOCATION_MB = 256
MAX_MEMORY_RETENTION_SECONDS = 15.0
MAX_CONCURRENT_MEMORY_REQUESTS = 2
BYTES_PER_MB = 1024 * 1024

_cpu_semaphore = asyncio.Semaphore(MAX_CONCURRENT_CPU_REQUESTS)
_memory_semaphore = asyncio.Semaphore(MAX_CONCURRENT_MEMORY_REQUESTS)

router = APIRouter(prefix="/stress", tags=["Stress Simulation"])


class CpuStressRequest(BaseModel):
    """Request payload for bounded CPU spike simulation."""

    duration_seconds: float = Field(
        default=1.0,
        gt=0.0,
        le=MAX_CPU_DURATION_SECONDS,
        description=(
            "Target CPU workload duration in seconds "
            f"(must be > 0 and <= {MAX_CPU_DURATION_SECONDS})."
        ),
    )


class CpuStressResponse(BaseModel):
    """Response payload summarizing a completed CPU spike simulation."""

    status: str
    workload_type: str
    requested_duration_seconds: float
    actual_duration_seconds: float
    pid: int
    message: str


class MemoryStressRequest(BaseModel):
    """Request payload for bounded memory growth simulation."""

    size_mb: int = Field(
        default=16,
        ge=1,
        le=MAX_MEMORY_ALLOCATION_MB,
        description=(
            "Amount of memory to allocate in MiB "
            f"(1 to {MAX_MEMORY_ALLOCATION_MB})."
        ),
    )
    retention_seconds: float = Field(
        default=1.0,
        gt=0.0,
        le=MAX_MEMORY_RETENTION_SECONDS,
        description=(
            "How long to retain allocated memory before releasing it in seconds "
            f"(must be > 0 and <= {MAX_MEMORY_RETENTION_SECONDS})."
        ),
    )


class MemoryStressResponse(BaseModel):
    """Response payload summarizing a completed memory growth simulation."""

    status: str
    workload_type: str
    allocated_mb: int
    retention_seconds: float
    pid: int
    message: str


def _run_cpu_workload(duration_seconds: float) -> float:
    """Execute a CPU-bound hashing and arithmetic loop for ``duration_seconds``.

    Runs inside a worker thread via ``asyncio.to_thread`` so the FastAPI
    event loop remains responsive.
    """
    start = time.perf_counter()
    deadline = start + duration_seconds
    # Hashing >= 2048 bytes allows CPython's hashlib to release the GIL
    # so the FastAPI asyncio event loop stays responsive under thread-pool load.
    payload_block = bytearray(b"tachyonpulse-cpu-seed" * 200)
    iteration = 0

    while time.perf_counter() < deadline:
        for _ in range(100):
            iteration += 1
            digest = hashlib.sha256(payload_block).digest()
            payload_block[:32] = digest

    return round(time.perf_counter() - start, 4)


@router.post(
    "/cpu",
    response_model=CpuStressResponse,
    status_code=status.HTTP_200_OK,
)
async def trigger_cpu_stress(
    payload: CpuStressRequest = Body(default_factory=CpuStressRequest),
) -> CpuStressResponse:
    """Run a bounded CPU-intensive workload in a thread pool without blocking asyncio."""
    try:
        await asyncio.wait_for(_cpu_semaphore.acquire(), timeout=0.01)
    except asyncio.TimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Maximum concurrent CPU stress requests ({MAX_CONCURRENT_CPU_REQUESTS}) "
                "reached. Please retry shortly."
            ),
        ) from exc

    try:
        actual_duration = await asyncio.to_thread(
            _run_cpu_workload,
            payload.duration_seconds,
        )
    finally:
        _cpu_semaphore.release()

    return CpuStressResponse(
        status="completed",
        workload_type="cpu_spike",
        requested_duration_seconds=payload.duration_seconds,
        actual_duration_seconds=actual_duration,
        pid=os.getpid(),
        message=(
            f"CPU spike workload completed in {actual_duration:.4f}s "
            f"(requested {payload.duration_seconds:.2f}s)."
        ),
    )


@router.post(
    "/memory",
    response_model=MemoryStressResponse,
    status_code=status.HTTP_200_OK,
)
async def trigger_memory_stress(
    payload: MemoryStressRequest = Body(default_factory=MemoryStressRequest),
) -> MemoryStressResponse:
    """Allocate bounded memory in 1 MiB chunks, retain briefly, and release safely."""
    try:
        await asyncio.wait_for(_memory_semaphore.acquire(), timeout=0.01)
    except asyncio.TimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Maximum concurrent memory stress requests ({MAX_CONCURRENT_MEMORY_REQUESTS}) "
                "reached. Please retry shortly."
            ),
        ) from exc

    chunks: list[bytearray] = []
    try:
        try:
            for _ in range(payload.size_mb):
                # Touch allocated bytes so OS pages are committed for profiler visibility.
                chunks.append(bytearray(b"\xab" * BYTES_PER_MB))
                await asyncio.sleep(0)
        except (MemoryError, OverflowError) as exc:
            logger.warning("Memory stress allocation failed at %d MB: %s", len(chunks), exc)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Insufficient memory to complete requested bounded allocation.",
            ) from exc

        await asyncio.sleep(payload.retention_seconds)
    finally:
        chunks.clear()
        del chunks
        gc.collect()
        _memory_semaphore.release()

    return MemoryStressResponse(
        status="completed",
        workload_type="memory_growth",
        allocated_mb=payload.size_mb,
        retention_seconds=payload.retention_seconds,
        pid=os.getpid(),
        message=(
            f"Allocated {payload.size_mb} MB in 1 MB chunks, retained for "
            f"{payload.retention_seconds:.2f}s, and released safely."
        ),
    )
