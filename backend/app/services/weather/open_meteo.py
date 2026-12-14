import asyncio
from collections import defaultdict
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import httpx
from geoalchemy2.shape import to_shape
from sqlalchemy import select

from app.db.session import SessionFactory
from app.models.weather import WeatherObservation, WeatherSyncRun, ZoneWeatherDaily
from app.models.zone import GasZone, WeatherPoint

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
DAILY_FIELDS = (
    "temperature_2m_mean",
    "temperature_2m_min",
    "temperature_2m_max",
    "precipitation_sum",
    "wind_speed_10m_max",
)
HOURLY_FIELDS = ("relative_humidity_2m", "surface_pressure")
RETRIES = 3
MAX_CONCURRENT_REQUESTS = 5


def _daily_records(payload: dict[str, Any]) -> list[dict[str, Any]]:
    daily = payload.get("daily")
    if not isinstance(daily, dict) or not isinstance(daily.get("time"), list):
        raise ValueError("Open-Meteo response has no daily time series")
    times = daily["time"]
    hourly = payload.get("hourly") or {}
    hourly_dates = hourly.get("time") or []
    records: list[dict[str, Any]] = []
    for index, day in enumerate(times):
        humidity_values: list[float] = []
        pressure_values: list[float] = []
        for hour_index, hour in enumerate(hourly_dates):
            if not hour.startswith(day):
                continue
            humidity = (hourly.get("relative_humidity_2m") or [])[hour_index]
            pressure = (hourly.get("surface_pressure") or [])[hour_index]
            if humidity is not None:
                humidity_values.append(float(humidity))
            if pressure is not None:
                pressure_values.append(float(pressure))

        def value(field: str, item_index: int = index) -> float | None:
            values = daily.get(field) or []
            item = values[item_index] if item_index < len(values) else None
            return float(item) if item is not None else None

        records.append(
            {
                "target_date": date.fromisoformat(day),
                "temperature_mean_c": value("temperature_2m_mean"),
                "temperature_min_c": value("temperature_2m_min"),
                "temperature_max_c": value("temperature_2m_max"),
                "wind_speed_max_ms": value("wind_speed_10m_max"),
                "relative_humidity_mean_pct": (
                    sum(humidity_values) / len(humidity_values) if humidity_values else None
                ),
                "precipitation_sum_mm": value("precipitation_sum"),
                "pressure_mean_hpa": sum(pressure_values) / len(pressure_values)
                if pressure_values
                else None,
            }
        )
    return records


async def fetch_point_weather(
    client: httpx.AsyncClient,
    latitude: float,
    longitude: float,
    source_kind: str,
    start_date: date | None = None,
    end_date: date | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    archive = source_kind != "forecast"
    url = ARCHIVE_URL if archive else FORECAST_URL
    params: dict[str, str | int | float] = {
        "latitude": latitude,
        "longitude": longitude,
        "daily": ",".join(DAILY_FIELDS),
        "hourly": ",".join(HOURLY_FIELDS),
        "timezone": "auto",
        "wind_speed_unit": "ms",
    }
    if archive:
        if start_date is None or end_date is None:
            raise ValueError("Archive weather requires a date range")
        params["start_date"] = start_date.isoformat()
        params["end_date"] = end_date.isoformat()
    else:
        params["forecast_days"] = 14

    last_error: Exception | None = None
    for attempt in range(RETRIES):
        try:
            response = await client.get(url, params=params)
            response.raise_for_status()
            payload = response.json()
            return _daily_records(payload), payload
        except httpx.HTTPStatusError as error:
            last_error = error
            if error.response.status_code < 500 and error.response.status_code != 429:
                raise
        except (httpx.TimeoutException, httpx.TransportError, ValueError) as error:
            last_error = error
        if attempt + 1 < RETRIES:
            await asyncio.sleep(0.25 * (2**attempt))
    if last_error is None:
        raise RuntimeError("Open-Meteo request failed without an error detail")
    raise last_error


async def run_weather_sync(
    sync_run_id: UUID,
    source_kind: str,
    start_date: date | None = None,
    end_date: date | None = None,
) -> None:
    with SessionFactory() as session:
        run = session.get(WeatherSyncRun, sync_run_id)
        if run is None:
            return
        run.status = "running"
        run.started_at = datetime.now(UTC)
        run.attempt_count += 1
        points = session.execute(
            select(
                WeatherPoint.id,
                WeatherPoint.zone_id,
                WeatherPoint.location,
                WeatherPoint.weight,
            )
            .join(GasZone, GasZone.id == WeatherPoint.zone_id)
            .where(WeatherPoint.is_active, GasZone.is_active)
        ).all()
        point_data = [
            (point_id, zone_id, to_shape(location).y, to_shape(location).x, float(weight))
            for point_id, zone_id, location, weight in points
        ]
        run.points_requested = len(point_data)
        session.commit()

    if not point_data:
        with SessionFactory() as session:
            run = session.get(WeatherSyncRun, sync_run_id)
            if run is not None:
                run.status = "failed"
                run.last_error = "No active weather sample points exist for active zones"
                run.finished_at = datetime.now(UTC)
                session.commit()
        return

    semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)
    fetched_at = datetime.now(UTC)
    async with httpx.AsyncClient(timeout=httpx.Timeout(20.0)) as client:
        async def fetch_one(point: tuple[UUID, UUID, float, float, float]):
            point_id, zone_id, latitude, longitude, weight = point
            async with semaphore:
                try:
                    records, payload = await fetch_point_weather(
                        client, latitude, longitude, source_kind, start_date, end_date
                    )
                    return (point_id, zone_id, weight, records, payload, None)
                except Exception as error:
                    return (point_id, zone_id, weight, [], {}, str(error))

        results = await asyncio.gather(*(fetch_one(point) for point in point_data))

    successful = [result for result in results if result[5] is None]
    errors = [result[5] for result in results if result[5] is not None]
    zone_days: dict[tuple[UUID, date], list[tuple[float, dict[str, Any]]]] = defaultdict(list)

    with SessionFactory() as session:
        run = session.get(WeatherSyncRun, sync_run_id)
        if run is None:
            return
        for point_id, zone_id, weight, records, payload, _ in successful:
            for record in records:
                session.add(
                    WeatherObservation(
                        weather_point_id=point_id,
                        sync_run_id=sync_run_id,
                        source_kind=source_kind,
                        forecast_issued_at=fetched_at if source_kind == "forecast" else None,
                        fetched_at=fetched_at,
                        raw_payload=payload,
                        **record,
                    )
                )
                zone_days[(zone_id, record["target_date"])].append((weight, record))

        for (zone_id, target_date), weighted_records in zone_days.items():
            weights = [weight for weight, _ in weighted_records]

            def weighted_mean(
                field: str, records: list[tuple[float, dict[str, Any]]] = weighted_records
            ) -> float | None:
                available = [
                    (weight, record[field])
                    for weight, record in records
                    if record[field] is not None
                ]
                total_weight = sum(weight for weight, _ in available)
                if not total_weight:
                    return None
                return sum(weight * value for weight, value in available) / total_weight

            minimums = [record["temperature_min_c"] for _, record in weighted_records]
            maximums = [record["temperature_max_c"] for _, record in weighted_records]
            session.add(
                ZoneWeatherDaily(
                    zone_id=zone_id,
                    target_date=target_date,
                    source_kind=source_kind,
                    forecast_issued_at=fetched_at if source_kind == "forecast" else None,
                    fetched_at=fetched_at,
                    point_count=len(weights),
                    temperature_mean_c=weighted_mean("temperature_mean_c"),
                    temperature_min_c=min(value for value in minimums if value is not None)
                    if any(value is not None for value in minimums)
                    else None,
                    temperature_max_c=max(value for value in maximums if value is not None)
                    if any(value is not None for value in maximums)
                    else None,
                    wind_speed_mean_ms=weighted_mean("wind_speed_max_ms"),
                    relative_humidity_mean_pct=weighted_mean("relative_humidity_mean_pct"),
                    precipitation_mean_mm=weighted_mean("precipitation_sum_mm"),
                    pressure_mean_hpa=weighted_mean("pressure_mean_hpa"),
                    aggregation_method="weather-point-weighted-mean",
                )
            )

        run.points_succeeded = len(successful)
        run.status = "failed" if not successful else "partial" if errors else "succeeded"
        run.last_error = "; ".join(errors[:5]) if errors else None
        run.finished_at = datetime.now(UTC)
        session.commit()