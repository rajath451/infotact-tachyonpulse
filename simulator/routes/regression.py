"""Controllable Commit A (baseline) vs. Commit B (CPU regression) simulator route."""

import asyncio
import hashlib
import os
import time
from typing import Literal

from fastapi import APIRouter, Body, HTTPException, status
from pydantic import BaseModel, Field

MAX_ITERATIONS = 2000
MAX_REGRESSION_MULTIPLIER = 10
MAX_CONCURRENT_REGRESSION_REQUESTS = 2

_regression_semaphore = asyncio.Semaphore(MAX_CONCURRENT_REGRESSION_REQUESTS)

router = APIRouter(prefix="/regression", tags=["Regression Simulation"])


class RegressionRequest(BaseModel):
    """Request payload selecting baseline (Commit A) or regression (Commit B) path."""

    commit: Literal["baseline", "regression"] = Field(
        default="regression",
        description="Select 'baseline' (Commit A fast path) or 'regression' (Commit B CPU regression).",
    )
    iterations: int = Field(
        default=150,
        ge=1,
        le=MAX_ITERATIONS,
        description=f"Base hashing iterations (1 to {MAX_ITERATIONS}).",
    )
    regression_multiplier: int = Field(
        default=4,
        ge=1,
        le=MAX_REGRESSION_MULTIPLIER,
        description=f"Extra work factor applied in Commit B regression mode (1 to {MAX_REGRESSION_MULTIPLIER}).",
    )


class RegressionResponse(BaseModel):
    """Response payload summarizing Commit A vs. Commit B CPU execution."""

    status: str
    commit: str
    workload_type: str
    iterations: int
    regression_multiplier: int
    elapsed_ms: float
    pid: int
    message: str


def _commit_a_fast_path(iterations: int) -> float:
    """Optimized Commit A CPU path (single-pass hashing with GIL-releasing buffer)."""
    start = time.perf_counter()
    block = bytearray(b"tachyonpulse-commit-a" * 200)
    for _ in range(iterations):
        digest = hashlib.sha256(block).digest()
        block[:32] = digest
    return round((time.perf_counter() - start) * 1000.0, 2)


def _redundant_recompute_loop(block: bytearray, iterations: int) -> None:
    """Intentional Commit B hotspot performing redundant nested hashing."""
    for idx in range(iterations):
        digest = hashlib.sha256(block).digest()
        block[:32] = digest
        if idx % 2 == 0:
            block[32:64] = hashlib.sha256(digest + block).digest()


def _legacy_unoptimized_transform(iterations: int, multiplier: int) -> None:
    """Intermediate Commit B frame visible in flamegraphs for before/after diffing."""
    block = bytearray(b"tachyonpulse-commit-b" * 200)
    for _ in range(multiplier):
        _redundant_recompute_loop(block, iterations)


def _commit_b_regression_path(iterations: int, multiplier: int) -> float:
    """Simulated Commit B CPU regression path with deeper call stack and extra CPU work."""
    start = time.perf_counter()
    _legacy_unoptimized_transform(iterations, multiplier)
    return round((time.perf_counter() - start) * 1000.0, 2)


@router.get("/status", status_code=status.HTTP_200_OK)
async def get_regression_status() -> dict[str, object]:
    """Return available Commit A / Commit B regression simulation modes and bounds."""
    return {
        "status": "ready",
        "modes": ["baseline", "regression"],
        "max_iterations": MAX_ITERATIONS,
        "max_regression_multiplier": MAX_REGRESSION_MULTIPLIER,
    }


@router.post(
    "/cpu",
    response_model=RegressionResponse,
    status_code=status.HTTP_200_OK,
)
async def trigger_cpu_regression(
    payload: RegressionRequest = Body(default_factory=RegressionRequest),
) -> RegressionResponse:
    """Execute either Commit A (baseline) or Commit B (regression) CPU path off-loop."""
    try:
        await asyncio.wait_for(_regression_semaphore.acquire(), timeout=0.01)
    except asyncio.TimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Maximum concurrent regression requests ({MAX_CONCURRENT_REGRESSION_REQUESTS}) "
                "reached. Please retry shortly."
            ),
        ) from exc

    try:
        if payload.commit == "baseline":
            elapsed_ms = await asyncio.to_thread(
                _commit_a_fast_path,
                payload.iterations,
            )
            effective_multiplier = 1
        else:
            elapsed_ms = await asyncio.to_thread(
                _commit_b_regression_path,
                payload.iterations,
                payload.regression_multiplier,
            )
            effective_multiplier = payload.regression_multiplier
    finally:
        _regression_semaphore.release()

    return RegressionResponse(
        status="completed",
        commit=payload.commit,
        workload_type="cpu_regression_diff",
        iterations=payload.iterations,
        regression_multiplier=effective_multiplier,
        elapsed_ms=elapsed_ms,
        pid=os.getpid(),
        message=(
            f"Executed {payload.commit} path ({payload.iterations} iterations, "
            f"multiplier={effective_multiplier}) in {elapsed_ms:.2f}ms."
        ),
    )
