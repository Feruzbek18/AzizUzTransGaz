from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, status
from sqlalchemy import select

from app.api.deps import AdminUser, CurrentUser, SessionDep
from app.models.forecasting import ForecastRun, ZoneForecast
from app.schemas.forecasting import (
    ForecastAccepted,
    ForecastCreate,
    ForecastRunRead,
    ZoneForecastRead,
)
from app.services.forecasting.predict import generate_forecasts

router = APIRouter(prefix="/forecasts", tags=["forecasts"])


def _read_run(session: SessionDep, run: ForecastRun) -> ForecastRunRead:
    forecasts = session.scalars(
        select(ZoneForecast)
        .where(ZoneForecast.forecast_run_id == run.id)
        .order_by(ZoneForecast.zone_id, ZoneForecast.target_date)
    ).all()
    return ForecastRunRead(
        id=run.id,
        model_id=run.model_id,
        horizon_days=run.horizon_days,
        status=run.status,
        generated_at=run.generated_at,
        input_snapshot=run.input_snapshot,
        forecasts=[ZoneForecastRead.model_validate(item) for item in forecasts],
        error_message=run.error_message,
    )


@router.post("", response_model=ForecastAccepted, status_code=status.HTTP_202_ACCEPTED)
def queue_forecast(
    payload: ForecastCreate,
    background_tasks: BackgroundTasks,
    session: SessionDep,
    admin: AdminUser,
) -> ForecastAccepted:
    run = ForecastRun(
        requested_by=admin.id,
        horizon_days=payload.horizon_days,
        status="queued",
        input_snapshot={"requested_at": datetime.now(UTC).isoformat()},
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    background_tasks.add_task(generate_forecasts, run.id, payload.horizon_days, admin.id)
    return ForecastAccepted(run_id=run.id, status=run.status)


@router.get("/runs", response_model=list[ForecastRunRead])
def list_forecast_runs(session: SessionDep, _: CurrentUser) -> list[ForecastRunRead]:
    runs = session.scalars(
        select(ForecastRun).order_by(ForecastRun.created_at.desc()).limit(50)
    ).all()
    return [_read_run(session, run) for run in runs]


@router.get("/runs/{run_id}", response_model=ForecastRunRead)
def get_forecast_run(run_id: UUID, session: SessionDep, _: CurrentUser) -> ForecastRunRead:
    run = session.get(ForecastRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Forecast run not found")
    return _read_run(session, run)


@router.get("/latest", response_model=ForecastRunRead)
def get_latest_forecast(
    session: SessionDep,
    _: CurrentUser,
    zone_id: UUID | None = None,
    horizon_days: int | None = None,
) -> ForecastRunRead:
    statement = select(ForecastRun).where(ForecastRun.status.in_(["succeeded", "partial"]))
    if horizon_days is not None:
        if horizon_days not in {1, 7, 10, 14}:
            raise HTTPException(status_code=422, detail="horizon_days must be 1, 7, 10, or 14")
        statement = statement.where(ForecastRun.horizon_days == horizon_days)
    run = session.scalar(statement.order_by(ForecastRun.generated_at.desc()).limit(1))
    if run is None:
        raise HTTPException(status_code=404, detail="No completed forecast is available")
    result = _read_run(session, run)
    if zone_id is not None:
        result.forecasts = [row for row in result.forecasts if row.zone_id == zone_id]
    return result
