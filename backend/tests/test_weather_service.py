import asyncio

import httpx
import pytest
from pydantic import ValidationError

from app.schemas.weather import WeatherSyncRequest
from app.services.weather.open_meteo import fetch_point_weather


def test_weather_request_requires_bounded_archive_dates() -> None:
    with pytest.raises(ValidationError):
        WeatherSyncRequest(source_kind="archive")
    with pytest.raises(ValidationError):
        WeatherSyncRequest(
            source_kind="historical", start_date="2025-01-01", end_date="2026-03-01"
        )


def test_forecast_fetch_parses_daily_and_hourly_weather() -> None:
    payload = {
        "daily": {
            "time": ["2026-12-11"],
            "temperature_2m_mean": [-2.0],
            "temperature_2m_min": [-5.0],
            "temperature_2m_max": [1.0],
            "precipitation_sum": [0.5],
            "wind_speed_10m_max": [6.0],
        },
        "hourly": {
            "time": ["2026-12-11T00:00", "2026-12-11T01:00", "2026-12-12T00:00"],
            "relative_humidity_2m": [80, 60, 30],
            "surface_pressure": [1000, 1020, 990],
        },
    }

    async def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await fetch_point_weather(client, 41.3, 69.2, "forecast")

    records, raw = asyncio.run(run())
    assert records[0]["temperature_mean_c"] == -2.0
    assert records[0]["relative_humidity_mean_pct"] == 70.0
    assert records[0]["pressure_mean_hpa"] == 1010.0
    assert records[0]["precipitation_sum_mm"] == 0.5
    assert raw["daily"]["time"] == ["2026-12-11"]