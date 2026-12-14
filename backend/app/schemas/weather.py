from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class WeatherSyncRequest(BaseModel):
    source_kind: Literal["forecast", "archive", "historical"] = "forecast"
    start_date: date | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def validate_date_range(self) -> "WeatherSyncRequest":
        if self.source_kind == "forecast":
            if self.start_date is not None or self.end_date is not None:
                raise ValueError("Forecast sync does not accept a date range")
            return self
        if self.start_date is None or self.end_date is None:
            raise ValueError("Archive sync requires start_date and end_date")
        if self.end_date < self.start_date:
            raise ValueError("end_date must not precede start_date")
        if (self.end_date - self.start_date).days > 365:
            raise ValueError("A single historical sync may cover at most 366 days")
        return self


class WeatherSyncAccepted(BaseModel):
    sync_run_id: UUID
    status: str


class WeatherSyncRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider: str
    status: str
    attempt_count: int
    points_requested: int
    points_succeeded: int
    started_at: datetime | None
    finished_at: datetime | None
    last_error: str | None
    created_at: datetime


class ZoneWeatherRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    zone_id: UUID
    target_date: date
    source_kind: str
    fetched_at: datetime
    point_count: int
    temperature_mean_c: float | None
    temperature_min_c: float | None
    temperature_max_c: float | None
    wind_speed_mean_ms: float | None
    relative_humidity_mean_pct: float | None
    precipitation_mean_mm: float | None
    pressure_mean_hpa: float | None


class WeatherQuery(BaseModel):
    start_date: date | None = None
    end_date: date | None = None
    source_kind: Literal["forecast", "archive", "historical"] | None = None
    limit: int = Field(default=30, ge=1, le=366)