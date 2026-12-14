from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import (
    GradientBoostingRegressor,
    HistGradientBoostingRegressor,
    RandomForestRegressor,
)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.pipeline import Pipeline
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionFactory
from app.models.consumption import DailyConsumption
from app.models.forecasting import Holiday, MLModel, ModelMetric, ModelRun
from app.models.weather import ZoneWeatherDaily
from app.models.zone import GasZone, ZoneStatistics

FEATURE_COLUMNS = [
    "temperature_mean_c",
    "temperature_min_c",
    "temperature_max_c",
    "hdd",
    "wind_speed_mean_ms",
    "relative_humidity_mean_pct",
    "precipitation_mean_mm",
    "pressure_mean_hpa",
    "lag_1_m3",
    "rolling_7_m3",
    "rolling_14_m3",
    "day_of_week",
    "month",
    "season",
    "is_weekend",
    "is_holiday",
    "population",
    "households",
    "industrial_facilities",
    "zone_key",
]
FEATURE_SCHEMA_VERSION = "gas-demand-v1"
MIN_TRAINING_ROWS = 30
MIN_ZONE_ROWS = 180


def build_feature_frame(
    consumption: pd.DataFrame,
    weather: pd.DataFrame | None = None,
    statistics: pd.DataFrame | None = None,
    holidays: pd.DataFrame | None = None,
) -> pd.DataFrame:
    frame = consumption.copy()
    frame["zone_id"] = frame["zone_id"].astype(str)
    frame["consumption_date"] = pd.to_datetime(frame["consumption_date"])
    frame = frame.sort_values(["zone_id", "consumption_date"]).reset_index(drop=True)

    weather_fields = {
        "temperature_mean_c": "temperature_mean_c",
        "temperature_min_c": "temperature_min_c",
        "temperature_max_c": "temperature_max_c",
        "wind_speed_mean_ms": "wind_speed_mean_ms",
        "relative_humidity_mean_pct": "relative_humidity_mean_pct",
        "precipitation_mean_mm": "precipitation_mean_mm",
        "pressure_mean_hpa": "pressure_mean_hpa",
    }
    if weather is not None and not weather.empty:
        weather_frame = weather.copy()
        weather_frame["zone_id"] = weather_frame["zone_id"].astype(str)
        weather_frame["target_date"] = pd.to_datetime(weather_frame["target_date"])
        weather_frame = weather_frame.sort_values("fetched_at").drop_duplicates(
            ["zone_id", "target_date"], keep="last"
        )
        frame = frame.merge(
            weather_frame[["zone_id", "target_date", *weather_fields]],
            left_on=["zone_id", "consumption_date"],
            right_on=["zone_id", "target_date"],
            how="left",
        ).drop(columns="target_date")
    else:
        for field in weather_fields:
            frame[field] = np.nan

    if statistics is not None and not statistics.empty:
        stats = statistics.copy()
        stats["zone_id"] = stats["zone_id"].astype(str)
        stats["effective_on"] = pd.to_datetime(stats["effective_on"])
        left = frame.sort_values(["consumption_date", "zone_id"])
        right = stats.sort_values(["effective_on", "zone_id"])
        frame = pd.merge_asof(
            left,
            right,
            left_on="consumption_date",
            right_on="effective_on",
            by="zone_id",
            direction="backward",
        )
    else:
        for field in ("population", "households", "industrial_facilities"):
            frame[field] = np.nan

    if holidays is not None and not holidays.empty:
        holiday_dates = holidays.copy()
        holiday_dates["holiday_date"] = pd.to_datetime(holiday_dates["holiday_date"])
        global_days = set(
            holiday_dates.loc[holiday_dates["region_id"].isna(), "holiday_date"].dt.date
        )
        region_days = {
            (str(region_id), day)
            for region_id, day in zip(
                holiday_dates.loc[holiday_dates["region_id"].notna(), "region_id"],
                holiday_dates.loc[holiday_dates["region_id"].notna(), "holiday_date"].dt.date,
                strict=True,
            )
        }
        frame["is_holiday"] = [
            float(
                day in global_days
                or (str(region_id), day) in region_days
            )
            for day, region_id in zip(
                frame["consumption_date"].dt.date,
                frame.get("region_id", pd.Series([None] * len(frame))),
                strict=True,
            )
        ]
    else:
        frame["is_holiday"] = 0.0

    frame["temperature_mean_c"] = pd.to_numeric(frame["temperature_mean_c"], errors="coerce")
    frame["hdd"] = (18.0 - frame["temperature_mean_c"]).clip(lower=0)
    frame["day_of_week"] = frame["consumption_date"].dt.day_of_week
    frame["month"] = frame["consumption_date"].dt.month
    frame["season"] = (frame["month"] % 12 // 3).astype(float)
    frame["is_weekend"] = (frame["day_of_week"] >= 5).astype(float)
    frame["zone_key"] = frame["zone_id"].map(
        lambda value: float(UUID(value).int % 1_000_000) / 1_000_000
    )

    grouped = frame.groupby("zone_id", sort=False)["total_m3"]
    frame["lag_1_m3"] = grouped.shift(1)
    frame["rolling_7_m3"] = grouped.transform(
        lambda values: values.shift(1).rolling(7, min_periods=1).mean()
    )
    frame["rolling_14_m3"] = grouped.transform(
        lambda values: values.shift(1).rolling(14, min_periods=1).mean()
    )
    frame = frame.dropna(subset=["lag_1_m3"]).reset_index(drop=True)
    return frame


def chronological_split(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    dates = sorted(pd.to_datetime(frame["consumption_date"]).unique())
    if len(dates) < 10:
        raise ValueError("At least 10 distinct consumption dates are required for time validation")
    train_end = max(1, int(len(dates) * 0.70))
    validation_end = max(train_end + 1, int(len(dates) * 0.85))
    validation_end = min(validation_end, len(dates) - 1)
    train_dates = set(dates[:train_end])
    validation_dates = set(dates[train_end:validation_end])
    test_dates = set(dates[validation_end:])
    train = frame[pd.to_datetime(frame["consumption_date"]).isin(train_dates)]
    validation = frame[pd.to_datetime(frame["consumption_date"]).isin(validation_dates)]
    test = frame[pd.to_datetime(frame["consumption_date"]).isin(test_dates)]
    return train, validation, test


def error_metrics(actual: np.ndarray, predicted: np.ndarray) -> dict[str, float | None]:
    nonzero = actual != 0
    mape = (
        float(np.mean(np.abs((actual[nonzero] - predicted[nonzero]) / actual[nonzero])) * 100)
        if nonzero.any()
        else None
    )
    return {
        "mae": float(mean_absolute_error(actual, predicted)),
        "rmse": float(np.sqrt(mean_squared_error(actual, predicted))),
        "mape": mape,
    }


def model_candidates() -> dict[str, Any]:
    estimators = {
        "linear_regression": LinearRegression(),
        "random_forest": RandomForestRegressor(
            n_estimators=160, min_samples_leaf=2, random_state=42, n_jobs=-1
        ),
        "gradient_boosting": GradientBoostingRegressor(random_state=42),
        "hist_gradient_boosting": HistGradientBoostingRegressor(random_state=42),
    }
    return {
        name: Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
                ("regressor", estimator),
            ]
        )
        for name, estimator in estimators.items()
    }


def _load_training_rows(session: Session, zone_id: UUID | None) -> pd.DataFrame:
    query = (
        select(
            DailyConsumption.zone_id,
            GasZone.region_id,
            DailyConsumption.consumption_date,
            DailyConsumption.total_m3,
        )
        .join(GasZone, GasZone.id == DailyConsumption.zone_id)
        .where(DailyConsumption.data_kind == "actual", GasZone.is_active)
    )
    if zone_id is not None:
        query = query.where(DailyConsumption.zone_id == zone_id)
    consumption = pd.DataFrame(
        session.execute(query).all(),
        columns=["zone_id", "region_id", "consumption_date", "total_m3"],
    )
    if consumption.empty:
        return consumption

    zone_ids = consumption["zone_id"].unique().tolist()
    weather_rows = session.execute(
        select(
            ZoneWeatherDaily.zone_id,
            ZoneWeatherDaily.target_date,
            ZoneWeatherDaily.fetched_at,
            ZoneWeatherDaily.temperature_mean_c,
            ZoneWeatherDaily.temperature_min_c,
            ZoneWeatherDaily.temperature_max_c,
            ZoneWeatherDaily.wind_speed_mean_ms,
            ZoneWeatherDaily.relative_humidity_mean_pct,
            ZoneWeatherDaily.precipitation_mean_mm,
            ZoneWeatherDaily.pressure_mean_hpa,
        ).where(
            ZoneWeatherDaily.zone_id.in_(zone_ids),
            ZoneWeatherDaily.source_kind.in_(["archive", "historical"]),
        )
    ).all()
    weather = pd.DataFrame(weather_rows, columns=[
        "zone_id", "target_date", "fetched_at", "temperature_mean_c", "temperature_min_c",
        "temperature_max_c", "wind_speed_mean_ms", "relative_humidity_mean_pct",
        "precipitation_mean_mm", "pressure_mean_hpa",
    ])
    stats_rows = session.execute(
        select(
            ZoneStatistics.zone_id,
            ZoneStatistics.effective_on,
            ZoneStatistics.population,
            ZoneStatistics.households,
            ZoneStatistics.industrial_facilities,
        ).where(ZoneStatistics.zone_id.in_(zone_ids))
    ).all()
    stats = pd.DataFrame(
        stats_rows,
        columns=["zone_id", "effective_on", "population", "households", "industrial_facilities"],
    )
    region_ids = consumption["region_id"].unique().tolist()
    holiday_rows = session.execute(
        select(Holiday.region_id, Holiday.holiday_date, Holiday.is_working_day_override).where(
            (Holiday.region_id.is_(None)) | (Holiday.region_id.in_(region_ids))
        )
    ).all()
    holidays = pd.DataFrame(
        holiday_rows, columns=["region_id", "holiday_date", "is_working_day_override"]
    )
    return build_feature_frame(consumption, weather, stats, holidays)


def train_and_store_model(model_run_id: UUID, requested_by: UUID, zone_id: UUID | None) -> None:
    with SessionFactory() as session:
        run = session.get(ModelRun, model_run_id)
        if run is None:
            return
        run.status = "running"
        run.training_started_at = datetime.now(UTC)
        session.commit()
        try:
            frame = _load_training_rows(session, zone_id)
            requested_zone_id = zone_id
            if zone_id is not None and len(frame) < MIN_ZONE_ROWS:
                frame = _load_training_rows(session, None)
                if len(frame) >= MIN_TRAINING_ROWS:
                    zone_id = None
                    run.configuration = {
                        "requested_zone_id": str(requested_zone_id),
                        "scope": "global_fallback",
                    }
            if len(frame) < MIN_TRAINING_ROWS:
                raise ValueError(
                    f"At least {MIN_TRAINING_ROWS} usable historical rows are required"
                )

            train, validation, test = chronological_split(frame)
            candidate_scores: dict[str, dict[str, float | None]] = {}
            best_name = ""
            best_score = float("inf")
            for name, candidate in model_candidates().items():
                candidate.fit(train[FEATURE_COLUMNS], train["total_m3"])
                metrics = error_metrics(
                    validation["total_m3"].to_numpy(dtype=float),
                    candidate.predict(validation[FEATURE_COLUMNS]),
                )
                candidate_scores[name] = metrics
                if metrics["mae"] is not None and metrics["mae"] < best_score:
                    best_name = name
                    best_score = metrics["mae"]

            combined = pd.concat([train, validation]).sort_values("consumption_date")
            final_model = model_candidates()[best_name]
            final_model.fit(combined[FEATURE_COLUMNS], combined["total_m3"])
            test_prediction = final_model.predict(test[FEATURE_COLUMNS])
            test_metrics = error_metrics(test["total_m3"].to_numpy(dtype=float), test_prediction)
            residual_width = float(
                np.quantile(np.abs(test["total_m3"].to_numpy(dtype=float) - test_prediction), 0.90)
            )

            final_model.fit(frame[FEATURE_COLUMNS], frame["total_m3"])
            model_id = uuid4()
            artifact_dir = Path(get_settings().storage_dir) / "models"
            artifact_dir.mkdir(parents=True, exist_ok=True)
            artifact_path = artifact_dir / f"{model_id}.joblib"
            joblib.dump(
                {
                    "pipeline": final_model,
                    "feature_columns": FEATURE_COLUMNS,
                    "residual_width_90": residual_width,
                    "algorithm": best_name,
                },
                artifact_path,
            )
            model_row = MLModel(
                id=model_id,
                zone_id=zone_id,
                name="gas-demand",
                version=datetime.now(UTC).strftime("%Y%m%d%H%M%S"),
                algorithm=best_name,
                artifact_uri=str(artifact_path),
                training_started_on=frame["consumption_date"].min().date(),
                training_ended_on=frame["consumption_date"].max().date(),
                feature_schema_version=FEATURE_SCHEMA_VERSION,
                is_active=True,
            )
            active_models = session.scalars(
                select(MLModel).where(
                    MLModel.name == "gas-demand",
                    MLModel.zone_id == zone_id,
                    MLModel.is_active,
                )
            ).all()
            for active in active_models:
                active.is_active = False
            session.add(model_row)
            session.flush()
            for split, metrics, count in (
                ("validation", candidate_scores[best_name], len(validation)),
                ("test", test_metrics, len(test)),
            ):
                session.add(
                    ModelMetric(
                        model_id=model_id,
                        data_split=split,
                        sample_count=count,
                        **metrics,
                    )
                )
            run.model_id = model_id
            run.status = "succeeded"
            run.result_summary = {
                "algorithm": best_name,
                "model_scope": "zone" if zone_id else "global",
                "candidate_validation": candidate_scores,
                "test": test_metrics,
                "sample_count": len(frame),
                "test_residual_p90_m3": residual_width,
            }
        except Exception as error:
            session.rollback()
            run = session.get(ModelRun, model_run_id)
            if run is not None:
                run.status = "failed"
                run.error_message = str(error)[:2000]
        finally:
            run = session.get(ModelRun, model_run_id)
            if run is not None:
                run.training_finished_at = datetime.now(UTC)
                session.commit()