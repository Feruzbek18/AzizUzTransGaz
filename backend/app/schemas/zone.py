import re
from datetime import date
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ZoneStatisticsInput(BaseModel):
    effective_on: date = Field(default_factory=date.today)
    population: int | None = Field(default=None, ge=0)
    households: int | None = Field(default=None, ge=0)
    industrial_facilities: int | None = Field(default=None, ge=0)
    supply_capacity_m3_day: float | None = Field(default=None, ge=0)


class ZoneCreate(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    name: str = Field(min_length=2, max_length=160)
    region_id: UUID
    district_id: UUID | None = None
    boundary: dict[str, Any]
    statistics: ZoneStatisticsInput | None = None

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not re.fullmatch(r"[A-Z0-9_-]+", normalized):
            raise ValueError("Code may contain only letters, digits, underscores, and hyphens")
        return normalized

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Name must not be blank")
        return normalized


class ZoneUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    district_id: UUID | None = None
    boundary: dict[str, Any] | None = None
    is_active: bool | None = None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Name must not be blank")
        return normalized

    @model_validator(mode="after")
    def require_changes(self) -> "ZoneUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided")
        for field in ("name", "boundary", "is_active"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} must not be null")
        return self


class ZoneStatisticsRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    effective_on: date
    population: int | None
    households: int | None
    industrial_facilities: int | None
    supply_capacity_m3_day: float | None
    source: str


class ZoneWeatherPointRead(BaseModel):
    id: UUID
    code: str
    longitude: float
    latitude: float
    weight: float


class ZoneRead(BaseModel):
    id: UUID
    code: str
    name: str
    region_id: UUID
    district_id: UUID | None
    boundary: dict[str, Any]
    center_point: dict[str, Any] | None
    is_active: bool
    statistics: list[ZoneStatisticsRead]
    weather_points: list[ZoneWeatherPointRead]


class GeoJSONImportResult(BaseModel):
    imported_count: int
    zone_ids: list[UUID]


class SelectedAreaRequest(BaseModel):
    region_code: str = Field(min_length=2, max_length=32)
    district_code: str = Field(min_length=2, max_length=32)


class SelectedAreaResult(BaseModel):
    zone: ZoneRead
    actual_consumption_rows: int