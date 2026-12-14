from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import joblib
import numpy as np
import pandas as pd
from sqlalchemy import select

from app.db.session import SessionFactory
from app.models.forecasting import (
    ForecastRun,
    Holiday,
    MLModel,
    PlannedSupply,
    ZoneForecast,
)
from app.models.weather import ZoneWeatherDaily
from app.models.zone import GasZone, ZoneStatistics
from app.services.forecasting.ml import FEATURE_COLUMNS, _load_training_rows


def _zone_key(zone_id: UUID) -> float:
    return float(zone_id.int % 1_000_000) / 1_000_000


def weather_only_demand_index(weather: Any | None) -> float:
    """Return a transparent relative weather-demand index, not estimated m3 volume."""
    if weather is None:
        return 100.0
    temperature = (
        float(weather.temperature_mean_c)
        if weather.temperature_mean_c is not None
        else 18.0
    )
    precipitation = (
        float(weather.precipitation_mean_mm)
        if weather.precipitation_mean_mm is not None
        else 0.0
    )
    humidity = (
        float(weather.relative_humidity_mean_pct)
        if weather.relative_humidity_mean_pct is not None
        else 50.0
    )
    hdd = max(18.0 - temperature, 0.0)
    index = 100.0 + (hdd * 3.0) + (max(precipitation, 0.0) * 1.5)
    index += max(50.0 - humidity, 0.0) * 0.05
    return round(max(50.0, min(index, 200.0)), 3)


def _make_future_row(
    zone_id: UUID,
    target_date: date,
    history: list[float],
    weather: Any | None,
    statistics: Any | None,
    region_id: UUID,
    holiday_dates: set[date],
    regional_holidays: set[tuple[UUID, date]],
) -> pd.DataFrame:
    temperature = (
        float(weather.temperature_mean_c)
        if weather and weather.temperature_mean_c is not None
        else np.nan
    )
    previous_7 = history[-7:]
    previous_14 = history[-14:]
    values = {
        "temperature_mean_c": temperature,
        "temperature_min_c": float(weather.temperature_min_c)
        if weather and weather.temperature_min_c is not None
        else np.nan,
        "temperature_max_c": float(weather.temperature_max_c)
        if weather and weather.temperature_max_c is not None
        else np.nan,
        "hdd": max(18.0 - temperature, 0.0) if not np.isnan(temperature) else np.nan,
        "wind_speed_mean_ms": float(weather.wind_speed_mean_ms)
        if weather and weather.wind_speed_mean_ms is not None
        else np.nan,
        "relative_humidity_mean_pct": float(weather.relative_humidity_mean_pct)
        if weather and weather.relative_humidity_mean_pct is not None
        else np.nan,
        "precipitation_mean_mm": float(weather.precipitation_mean_mm)
        if weather and weather.precipitation_mean_mm is not None
        else np.nan,
        "pressure_mean_hpa": float(weather.pressure_mean_hpa)
        if weather and weather.pressure_mean_hpa is not None
        else np.nan,
        "lag_1_m3": history[-1],
        "rolling_7_m3": float(np.mean(previous_7)),
        "rolling_14_m3": float(np.mean(previous_14)),
        "day_of_week": target_date.weekday(),
        "month": target_date.month,
        "season": (target_date.month % 12) // 3,
        "is_weekend": float(target_date.weekday() >= 5),
        "is_holiday": float(
            target_date in holiday_dates or (region_id, target_date) in regional_holidays
        ),
        "population": statistics.population if statistics else np.nan,
        "households": statistics.households if statistics else np.nan,
        "industrial_facilities": statistics.industrial_facilities if statistics else np.nan,
        "zone_key": _zone_key(zone_id),
    }
    return pd.DataFrame([{column: values[column] for column in FEATURE_COLUMNS}])


def generate_forecasts(forecast_run_id: UUID, horizon_days: int, requested_by: UUID) -> None:
    with SessionFactory() as session:
        run = session.get(ForecastRun, forecast_run_id)
        if run is None:
            return
        run.status = "running"
        session.commit()
        try:
            global_model = session.scalar(
                select(MLModel)
                .where(MLModel.zone_id.is_(None), MLModel.name == "gas-demand", MLModel.is_active)
                .order_by(MLModel.trained_at.desc())
            )
            zones = session.scalars(
                select(GasZone).where(GasZone.is_active).order_by(GasZone.code)
            ).all()
            zone_ids = [zone.id for zone in zones]
            if not zones:
                raise ValueError("No active geozones are available for forecasting")

            zone_models = {
                model.zone_id: model
                for model in session.scalars(
                    select(MLModel).where(
                        MLModel.zone_id.in_(zone_ids),
                        MLModel.name == "gas-demand",
                        MLModel.is_active,
                    )
                ).all()
            }
            history_frame = _load_training_rows(session, None)
            future_start = datetime.now(UTC).date() + timedelta(days=1)
            future_end = future_start + timedelta(days=horizon_days - 1)
            forecast_weather = session.scalars(
                select(ZoneWeatherDaily)
                .where(
                    ZoneWeatherDaily.zone_id.in_(zone_ids),
                    ZoneWeatherDaily.source_kind == "forecast",
                    ZoneWeatherDaily.target_date.between(future_start, future_end),
                )
                .order_by(ZoneWeatherDaily.fetched_at.desc())
            ).all()
            weather_by_key = {}
            for weather_row in forecast_weather:
                weather_by_key.setdefault(
                    (weather_row.zone_id, weather_row.target_date), weather_row
                )

            if history_frame.empty:
                fallback_rows: list[ZoneForecast] = []
                weather_keys_available = len(weather_by_key)
                for zone in zones:
                    for day_offset in range(horizon_days):
                        target_date = future_start + timedelta(days=day_offset)
                        weather_row = weather_by_key.get((zone.id, target_date))
                        index = weather_only_demand_index(weather_row)
                        demand_change = index - 100.0
                        fallback_rows.append(
                            ZoneForecast(
                                forecast_run_id=forecast_run_id,
                                zone_id=zone.id,
                                target_date=target_date,
                                predicted_m3=index,
                                lower_m3=None,
                                upper_m3=None,
                                demand_change_pct=demand_change,
                                risk_level="unknown",
                                risk_basis="estimated_demand_only",
                                supply_capacity_m3=None,
                                planned_supply_m3=None,
                                estimated_shortfall_m3=None,
                            )
                        )

                if not fallback_rows:
                    raise ValueError("No zones are available for a weather-only estimate")
                session.add_all(fallback_rows)
                run.status = "partial"
                run.generated_at = datetime.now(UTC)
                run.input_snapshot = {
                    "method": "weather_only_relative_index",
                    "units": "relative_index",
                    "baseline_index": 100,
                    "real_gas_volume_available": False,
                    "weather_points_with_forecast": weather_keys_available,
                    "risk_note": (
                        "Estimated only; no actual gas consumption history is available. "
                        "Values are relative demand indices, not cubic metres."
                    ),
                }
                session.commit()
                return

            if global_model is None and not zone_models:
                raise ValueError("No active trained model is available")

            stats = session.scalars(
                select(ZoneStatistics)
                .where(
                    ZoneStatistics.zone_id.in_(zone_ids), ZoneStatistics.effective_on <= future_end
                )
                .order_by(ZoneStatistics.effective_on.desc())
            ).all()
            stats_by_zone = {}
            for row in stats:
                stats_by_zone.setdefault(row.zone_id, row)

            region_ids = [zone.region_id for zone in zones]
            holidays = session.scalars(
                select(Holiday).where(
                    (Holiday.region_id.is_(None)) | (Holiday.region_id.in_(region_ids)),
                    Holiday.holiday_date.between(future_start, future_end),
                )
            ).all()
            holiday_dates = {row.holiday_date for row in holidays if row.region_id is None}
            regional_holidays = {
                (row.region_id, row.holiday_date) for row in holidays if row.region_id is not None
            }
            planned_rows = session.scalars(
                select(PlannedSupply).where(
                    PlannedSupply.zone_id.in_(zone_ids),
                    PlannedSupply.supply_date.between(future_start, future_end),
                )
            ).all()
            planned_by_key = {
                (row.zone_id, row.supply_date): row.planned_m3 for row in planned_rows
            }

            generated: list[ZoneForecast] = []
            skipped_zones: list[str] = []
            model_ids_used: dict[str, str] = {}
            for zone in zones:
                model_row = zone_models.get(zone.id) or global_model
                zone_history = history_frame[history_frame["zone_id"] == str(zone.id)].sort_values(
                    "consumption_date"
                )
                if model_row is None or zone_history.empty:
                    skipped_zones.append(zone.code)
                    continue
                artifact_path = Path(model_row.artifact_uri)
                if not artifact_path.exists():
                    skipped_zones.append(zone.code)
                    continue
                artifact = joblib.load(artifact_path)
                pipeline = artifact["pipeline"]
                residual_width = float(artifact.get("residual_width_90", 0.0))
                history_values = zone_history["total_m3"].astype(float).tolist()
                model_ids_used[zone.code] = str(model_row.id)

                for day_offset in range(horizon_days):
                    target_date = future_start + timedelta(days=day_offset)
                    weather_row = weather_by_key.get((zone.id, target_date))
                    feature_row = _make_future_row(
                        zone.id,
                        target_date,
                        history_values,
                        weather_row,
                        stats_by_zone.get(zone.id),
                        zone.region_id,
                        holiday_dates,
                        regional_holidays,
                    )
                    predicted = max(0.0, float(pipeline.predict(feature_row)[0]))
                    baseline = float(np.mean(history_values[-7:])) if history_values else 0.0
                    demand_change = (
                        ((predicted - baseline) / baseline * 100) if baseline > 0 else None
                    )
                    capacity = (
                        float(stats_by_zone[zone.id].supply_capacity_m3_day)
                        if zone.id in stats_by_zone
                        and stats_by_zone[zone.id].supply_capacity_m3_day is not None
                        else None
                    )
                    planned = planned_by_key.get((zone.id, target_date))
                    planned_value = float(planned) if planned is not None else None
                    available_supply = [
                        value for value in (capacity, planned_value) if value is not None
                    ]
                    if available_supply:
                        supply_limit = min(available_supply)
                        shortfall = max(0.0, predicted - supply_limit)
                        risk_basis = "supply_data"
                        risk_level = (
                            "high"
                            if shortfall > 0
                            else "elevated"
                            if predicted >= supply_limit * 0.9
                            else "normal"
                        )
                    else:
                        shortfall = None
                        risk_basis = "estimated_demand_only"
                        change = demand_change or 0.0
                        risk_level = (
                            "high" if change >= 30 else "elevated" if change >= 15 else "normal"
                        )

                    generated.append(
                        ZoneForecast(
                            forecast_run_id=forecast_run_id,
                            zone_id=zone.id,
                            target_date=target_date,
                            predicted_m3=predicted,
                            lower_m3=max(0.0, predicted - residual_width),
                            upper_m3=predicted + residual_width,
                            demand_change_pct=demand_change,
                            risk_level=risk_level,
                            risk_basis=risk_basis,
                            supply_capacity_m3=capacity,
                            planned_supply_m3=planned_value,
                            estimated_shortfall_m3=shortfall,
                        )
                    )
                    history_values.append(predicted)

            if not generated:
                raise ValueError("No zones have enough actual history and an available model")
            session.add_all(generated)
            run.model_id = global_model.id if global_model else next(iter(zone_models.values())).id
            run.status = "partial" if skipped_zones else "succeeded"
            run.generated_at = datetime.now(UTC)
            run.input_snapshot = {
                "model_ids_by_zone": model_ids_used,
                "weather_points_with_forecast": len(weather_by_key),
                "skipped_zones": skipped_zones,
                "risk_note": "estimated_demand_only is not a confirmed supply shortage",
            }
        except Exception as error:
            session.rollback()
            run = session.get(ForecastRun, forecast_run_id)
            if run is not None:
                run.status = "failed"
                run.error_message = str(error)[:2000]
        session.commit()
