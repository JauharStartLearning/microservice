from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies import get_health_service
from app.core.config import Settings
from app.core.gateway_auth import get_settings
from app.shared.health import HealthService
from app.shared.responses import ERROR_RESPONSES, ApiResponse, ok

router = APIRouter(prefix="/health", tags=["health"], responses=ERROR_RESPONSES)


@router.get("/live", response_model=ApiResponse[dict[str, str]])
async def live() -> ApiResponse[dict[str, str]]:
    return ok({"status": "alive"})


@router.get("/ready", response_model=ApiResponse[dict[str, str]])
async def ready(
    service: Annotated[HealthService, Depends(get_health_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ApiResponse[dict[str, str]]:
    await service.check(settings.db_ready_timeout)
    return ok({"status": "ready"})
