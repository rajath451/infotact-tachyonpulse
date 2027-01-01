"""Controllable health-check route supporting simulated hangs for FR-09."""

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Query, status

SERVICE_NAME = "TachyonPulse Simulator"
MAX_HANG_SECONDS = 10.0

router = APIRouter(tags=["Health"])


@router.get("/health", status_code=status.HTTP_200_OK)
async def health_check(
    hang: Annotated[
        bool,
        Query(
            description="When true, delay response by hang_seconds to simulate a health-check hang (FR-09).",
        ),
    ] = False,
    hang_seconds: Annotated[
        float,
        Query(
            gt=0.0,
            le=MAX_HANG_SECONDS,
            description=f"Simulated hang duration in seconds when hang=true (max {MAX_HANG_SECONDS}s).",
        ),
    ] = 2.0,
) -> dict[str, Any]:
    """Return service health status, or delay when ``hang=true`` for hang-dump testing."""
    if hang:
        await asyncio.sleep(hang_seconds)
        return {
            "status": "healthy",
            "service": SERVICE_NAME,
            "hang_simulated": True,
            "hang_seconds": hang_seconds,
        }

    return {
        "status": "healthy",
        "service": SERVICE_NAME,
    }
