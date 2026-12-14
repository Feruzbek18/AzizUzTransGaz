from collections import defaultdict
from datetime import date
from typing import Any

from fastapi import APIRouter
from geoalchemy2.shape import to_shape
from shapely.geometry import mapping
from sqlalchemy import select

from app.api.deps import CurrentUser, SessionDep
from app.models.consumption import DailyConsumption
from app.models.forecasting import ForecastRun, MLModel, ModelMetric, ZoneForecast
from app.models.weather import ZoneWeatherDaily
from app.models.zone import GasZone
from app.schemas.forecasting import DashboardSummary, DashboardZone

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummary)
def get_dashboard_summary(session: SessionDep, _: CurrentUser) -> DashboardSummary:
    zones = session.scalars(select(GasZone).where(GasZone.is_active).order_by(GasZone.code)).all()
    zone_ids = [zone.id for zone in zones]
    if not zones:
        return DashboardSummary(
            data_status="no_actual_data",
            total_actual_m3=None,
            latest_actual_date=None,
            tomorrow_total_m3=None,
            forecast_7d_total_m3=None,
            forecast_14d_total_m3=None,
            model_accuracy_mae=None,
        )

    latest_by_zone: dict[Any, tuple[date, float]] = {}
    actual_rows = session.execute(
        select(
            DailyConsumption.zone_id,
            DailyConsumption.consumption_date,
            DailyConsumption.total_m3,
        )
        .where(DailyConsumption.zone_id.in_(zone_ids), DailyConsumption.data_kind == "actual")
        .order_by(DailyConsumption.consumption_date.desc())
    ).all()
    for zone_id, consumption_date, total in actual_rows:
        latest_by_zone.setdefault(zone_id, (consumption_date, float(total)))
    latest_actual_date = max((value[0] for value in latest_by_zone.values()), default=None)
    total_actual = sum(value[1] for value in latest_by_zone.values()) if latest_by_zone else None

    latest_run = session.scalar(
        select(ForecastRun)
        .where(ForecastRun.status.in_(["succeeded", "partial"]))
        .order_by(ForecastRun.generated_at.desc())
        .limit(1)
    )
    forecasts: dict[Any, list[ZoneForecast]] = defaultdict(list)
    if latest_run is not None:
        for row in session.scalars(
            select(ZoneForecast).where(ZoneForecast.forecast_run_id == latest_run.id)
        ):
            forecasts[row.zone_id].append(row)

    tomorrow_total = seven_total = fourteen_total = None
    if latest_run is not None:
        grouped_dates: dict[date, float] = defaultdict(float)
        for rows in forecasts.values():
            for row in rows:
                grouped_dates[row.target_date] += float(row.predicted_m3)
        ordered_dates = sorted(grouped_dates)
        if ordered_dates:
            tomorrow_total = grouped_dates[ordered_dates[0]]
            seven_total = sum(grouped_dates[day] for day in ordered_dates[:7])
            fourteen_total = sum(grouped_dates[day] for day in ordered_dates[:14])

    weather_rows = session.scalars(
        select(ZoneWeatherDaily)
        .where(
            ZoneWeatherDaily.zone_id.in_(zone_ids),
            ZoneWeatherDaily.source_kind == "forecast",
        )
        .order_by(ZoneWeatherDaily.fetched_at.desc())
    ).all()
    weather_by_zone = {}
    for weather in weather_rows:
        weather_by_zone.setdefault(weather.zone_id, weather)

    metric = None
    if latest_run is not None and latest_run.model_id is not None:
        metric = session.scalar(
            select(ModelMetric).where(
                ModelMetric.model_id == latest_run.model_id,
                ModelMetric.data_split == "test",
            )
        )
    elif latest_run is None:
        active_model = session.scalar(
            select(MLModel).where(MLModel.zone_id.is_(None), MLModel.is_active).limit(1)
        )
        if active_model:
            metric = session.scalar(
                select(ModelMetric).where(
                    ModelMetric.model_id == active_model.id,
                    ModelMetric.data_split == "test",
                )
            )

    zone_responses = []
    for zone in zones:
        rows = sorted(forecasts.get(zone.id, []), key=lambda row: row.target_date)
        today_value = latest_by_zone.get(zone.id)
        first_forecast = rows[0] if rows else None
        weather = weather_by_zone.get(zone.id)
        zone_responses.append(
            DashboardZone(
                zone_id=zone.id,
                code=zone.code,
                name=zone.name,
                region_id=zone.region_id,
                boundary=mapping(to_shape(zone.boundary)),
                current_consumption_m3=today_value[1] if today_value else None,
                tomorrow_forecast_m3=float(first_forecast.predicted_m3) if first_forecast else None,
                forecast_7d_m3=sum(float(row.predicted_m3) for row in rows[:7]) if rows else None,
                forecast_14d_m3=sum(float(row.predicted_m3) for row in rows[:14]) if rows else None,
                demand_change_pct=float(first_forecast.demand_change_pct)
                if first_forecast and first_forecast.demand_change_pct is not None
                else None,
                risk_level=first_forecast.risk_level if first_forecast else "unknown",
                risk_basis=first_forecast.risk_basis if first_forecast else "estimated_demand_only",
                temperature_mean_c=float(weather.temperature_mean_c)
                if weather and weather.temperature_mean_c is not None
                else None,
            )
        )

    return DashboardSummary(
        data_status="available" if latest_by_zone else "no_actual_data",
        total_actual_m3=total_actual,
        latest_actual_date=latest_actual_date,
        tomorrow_total_m3=tomorrow_total,
        forecast_7d_total_m3=seven_total,
        forecast_14d_total_m3=fourteen_total,
        model_accuracy_mae=float(metric.mae) if metric and metric.mae is not None else None,
        zones=zone_responses,
    )
