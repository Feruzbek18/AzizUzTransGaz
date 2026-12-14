from datetime import date, timedelta
from uuid import uuid4

import pandas as pd
import pytest
from pydantic import ValidationError

from app.schemas.forecasting import ForecastCreate
from app.services.forecasting.ml import build_feature_frame, chronological_split
from app.services.forecasting.predict import _make_future_row, weather_only_demand_index


def test_lag_and_rolling_features_use_only_prior_observations() -> None:
    zone_id = uuid4()
    start = date(2025, 1, 1)
    consumption = pd.DataFrame(
        [
            {
                "zone_id": zone_id,
                "region_id": uuid4(),
                "consumption_date": start + timedelta(days=index),
                "total_m3": 100 + index,
            }
            for index in range(12)
        ]
    )

    features = build_feature_frame(consumption)

    assert len(features) == 11
    second_day = features.iloc[0]
    assert second_day["consumption_date"].date() == start + timedelta(days=1)
    assert second_day["lag_1_m3"] == 100
    assert second_day["rolling_7_m3"] == 100
    eighth_day = features.iloc[6]
    assert eighth_day["lag_1_m3"] == 106
    assert eighth_day["rolling_7_m3"] == 103


def test_temporal_split_keeps_validation_and_test_after_training() -> None:
    zone_id = uuid4()
    start = date(2025, 1, 1)
    frame = pd.DataFrame(
        [
            {"zone_id": zone_id, "consumption_date": start + timedelta(days=index)}
            for index in range(20)
        ]
    )
    train, validation, test = chronological_split(frame)

    assert train["consumption_date"].max() < validation["consumption_date"].min()
    assert validation["consumption_date"].max() < test["consumption_date"].min()
    assert len(train) + len(validation) + len(test) == len(frame)


def test_future_feature_row_uses_recursive_history_and_weather_forecast() -> None:
    zone_id = uuid4()
    region_id = uuid4()
    target_date = date(2026, 12, 11)
    future = _make_future_row(
        zone_id=zone_id,
        target_date=target_date,
        history=[100.0, 120.0, 140.0],
        weather=type(
            "Weather",
            (),
            {
                "temperature_mean_c": -4.0,
                "temperature_min_c": -8.0,
                "temperature_max_c": 0.0,
                "wind_speed_mean_ms": 4.0,
                "relative_humidity_mean_pct": 70.0,
                "precipitation_mean_mm": 1.0,
                "pressure_mean_hpa": 1012.0,
            },
        )(),
        statistics=None,
        region_id=region_id,
        holiday_dates=set(),
        regional_holidays=set(),
    )

    assert future.iloc[0]["lag_1_m3"] == 140.0
    assert future.iloc[0]["rolling_7_m3"] == 120.0
    assert future.iloc[0]["hdd"] == 22.0
    assert future.iloc[0]["temperature_min_c"] == -8.0


def test_forecast_api_only_accepts_supported_horizons() -> None:
    assert ForecastCreate(horizon_days=14).horizon_days == 14
    with pytest.raises(ValidationError):
        ForecastCreate(horizon_days=9)


def test_weather_only_fallback_is_relative_not_cubic_metre_volume() -> None:
    cold_weather = type(
        "Weather",
        (),
        {
            "temperature_mean_c": -2.0,
            "precipitation_mean_mm": 5.0,
            "relative_humidity_mean_pct": 80.0,
        },
    )()
    mild_weather = type(
        "Weather",
        (),
        {
            "temperature_mean_c": 18.0,
            "precipitation_mean_mm": 0.0,
            "relative_humidity_mean_pct": 50.0,
        },
    )()

    cold_index = weather_only_demand_index(cold_weather)
    mild_index = weather_only_demand_index(mild_weather)

    assert cold_index > mild_index
    assert 50.0 <= mild_index <= 200.0