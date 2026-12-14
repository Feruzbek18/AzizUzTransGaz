from fastapi import APIRouter

from app.api.routes import (
    auth,
    dashboard,
    forecasts,
    health,
    imports,
    models,
    regions,
    users,
    weather,
    zones,
)
from app.core.config import get_settings

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router, prefix=get_settings().api_v1_prefix)
api_router.include_router(users.router, prefix=get_settings().api_v1_prefix)
api_router.include_router(regions.router, prefix=get_settings().api_v1_prefix)
api_router.include_router(zones.router, prefix=get_settings().api_v1_prefix)
api_router.include_router(weather.router, prefix=get_settings().api_v1_prefix)
api_router.include_router(imports.router, prefix=get_settings().api_v1_prefix)
api_router.include_router(models.router, prefix=get_settings().api_v1_prefix)
api_router.include_router(forecasts.router, prefix=get_settings().api_v1_prefix)
api_router.include_router(dashboard.router, prefix=get_settings().api_v1_prefix)
