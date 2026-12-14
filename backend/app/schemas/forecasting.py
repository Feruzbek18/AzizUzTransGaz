from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ModelTrainRequest(BaseModel):
    zone_id: UUID | None = None


class ModelRunAccepted(BaseModel):
    run_id: UUID
    status: str


class ModelRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    model_id: UUID | None
    status: str
    training_started_at: datetime | None
    training_finished_at: datetime | None
    result_summary: dict[str, Any]
    error_message: str | None
    created_at: datetime


class ModelRead(BaseModel):
    id: UUID
    name: str
    version: str
    zone_id: UUID | None
    algorithm: str
    is_active: bool
    trained_at: datetime
    training_started_on: date | None
    training_ended_on: date | None
    test_mae: float | None = None
    test_rmse: float | None = None
    test_mape: float | None = None


class ForecastCreate(BaseModel):
    horizon_days: Literal[1, 7, 10, 14] = 14


class ForecastAccepted(BaseModel):
    run_id: UUID
    status: str


class ZoneForecastRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    zone_id: UUID
    target_date: date
    predicted_m3: float
    lower_m3: float | None
    upper_m3: float | None
    demand_change_pct: float | None
    risk_level: str
    risk_basis: str
    supply_capacity_m3: float | None
    planned_supply_m3: float | None
    estimated_shortfall_m3: float | None


class ForecastRunRead(BaseModel):
    id: UUID
    model_id: UUID | None
    horizon_days: int
    status: str
    generated_at: datetime | None
    input_snapshot: dict[str, Any] = Field(default_factory=dict)
    forecasts: list[ZoneForecastRead]
    error_message: str | None


class DashboardZone(BaseModel):
    zone_id: UUID
    code: str
    name: str
    region_id: UUID
    boundary: dict[str, Any]
    current_consumption_m3: float | None
    tomorrow_forecast_m3: float | None
    forecast_7d_m3: float | None
    forecast_14d_m3: float | None
    demand_change_pct: float | None
    risk_level: str
    risk_basis: str
    temperature_mean_c: float | None


class DashboardSummary(BaseModel):
    data_status: Literal["available", "no_actual_data"]
    total_actual_m3: float | None
    latest_actual_date: date | None
    tomorrow_total_m3: float | None
    forecast_7d_total_m3: float | None
    forecast_14d_total_m3: float | None
    model_accuracy_mae: float | None
    zones: list[DashboardZone] = Field(default_factory=list)