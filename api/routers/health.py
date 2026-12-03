from __future__ import annotations

from fastapi import APIRouter

from api.schemas.health import HealthResponse
from api.settings import API_VERSION

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Liveness only: no auth, no database access, nothing about the deployment."""
    return HealthResponse(status="ok", version=API_VERSION)
