from datetime import date
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, status
from sqlalchemy import select

from app.api.deps import AdminUser, CurrentUser, SessionDep
from app.models.weather import WeatherSyncRun, ZoneWeatherDaily
from app.models.zone import GasZone
from app.schemas.weather import (
    WeatherSyncAccepted,
    WeatherSyncRequest,
    WeatherSyncRunRead,
    ZoneWeatherRead,
)
from app.services.weather.open_meteo import run_weather_sync

router = APIRouter(prefix="/weather", tags=["weather"])


@router.post(
    "/sync",
    response_model=WeatherSyncAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue Open-Meteo sync for active weather points (admin only)",
)
def queue_weather_sync(
    payload: WeatherSyncRequest,
    background_tasks: BackgroundTasks,
    session: SessionDep,
    _: AdminUser,
) -> WeatherSyncAccepted:
    run = WeatherSyncRun(
        provider="open-meteo",
        requested_for_date=payload.start_date,
        status="queued",
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    background_tasks.add_task(
        run_weather_sync,
        run.id,
        payload.source_kind,
        payload.start_date,
        payload.end_date,
    )
    return WeatherSyncAccepted(sync_run_id=run.id, status=run.status)


@router.get("/sync-runs", response_model=list[WeatherSyncRunRead])
def list_weather_sync_runs(session: SessionDep, _: AdminUser) -> list[WeatherSyncRun]:
    statement = select(WeatherSyncRun).order_by(WeatherSyncRun.created_at.desc()).limit(50)
    return list(session.scalars(statement))


@router.get("/zones/{zone_id}", response_model=list[ZoneWeatherRead])
def get_zone_weather(
    zone_id: UUID,
    session: SessionDep,
    _: CurrentUser,
    start_date: date | None = None,
    end_date: date | None = None,
    source_kind: str | None = None,
    limit: int = 30,
) -> list[ZoneWeatherDaily]:
    if session.get(GasZone, zone_id) is None:
        raise HTTPException(status_code=404, detail="Geozone not found")
    if not 1 <= limit <= 366:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 366")
    statement = select(ZoneWeatherDaily).where(ZoneWeatherDaily.zone_id == zone_id)
    if start_date is not None:
        statement = statement.where(ZoneWeatherDaily.target_date >= start_date)
    if end_date is not None:
        statement = statement.where(ZoneWeatherDaily.target_date <= end_date)
    if source_kind is not None:
        if source_kind not in {"forecast", "archive", "historical"}:
            raise HTTPException(status_code=422, detail="Unsupported weather source_kind")
        statement = statement.where(ZoneWeatherDaily.source_kind == source_kind)
    statement = statement.order_by(ZoneWeatherDaily.target_date).limit(limit)
    return list(session.scalars(statement))