from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.db.base import Base

JSON_VALUE = JSON().with_variant(JSONB, "postgresql")


class Holiday(Base):
    __tablename__ = "holidays"
    __table_args__ = ({"schema": "gas_forecast"},)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    region_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("gas_forecast.regions.id", ondelete="CASCADE")
    )
    holiday_date: Mapped[date] = mapped_column(Date, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    is_working_day_override: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    source: Mapped[str] = mapped_column(String(64), nullable=False, server_default=text("'admin'"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PlannedSupply(Base):
    __tablename__ = "planned_supply"
    __table_args__ = (
        UniqueConstraint(
            "zone_id", "supply_date", "source", name="uq_planned_supply_zone_date_source"
        ),
        {"schema": "gas_forecast"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    zone_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("gas_forecast.gas_zones.id", ondelete="CASCADE"),
        nullable=False,
    )
    supply_date: Mapped[date] = mapped_column(Date, nullable=False)
    planned_m3: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False)
    source: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MLModel(Base):
    __tablename__ = "ml_models"
    __table_args__ = ({"schema": "gas_forecast"},)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    zone_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("gas_forecast.gas_zones.id", ondelete="RESTRICT")
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    algorithm: Mapped[str] = mapped_column(String(64), nullable=False)
    artifact_uri: Mapped[str] = mapped_column(String(512), nullable=False)
    training_started_on: Mapped[date | None] = mapped_column(Date)
    training_ended_on: Mapped[date | None] = mapped_column(Date)
    feature_schema_version: Mapped[str] = mapped_column(String(32), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    trained_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ModelRun(Base):
    __tablename__ = "model_runs"
    __table_args__ = ({"schema": "gas_forecast"},)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    requested_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("gas_forecast.app_users.id", ondelete="SET NULL")
    )
    model_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("gas_forecast.ml_models.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    training_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    training_finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    configuration: Mapped[dict[str, Any]] = mapped_column(
        JSON_VALUE, nullable=False, server_default=text("'{}'")
    )
    result_summary: Mapped[dict[str, Any]] = mapped_column(
        JSON_VALUE, nullable=False, server_default=text("'{}'")
    )
    error_message: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ModelMetric(Base):
    __tablename__ = "model_metrics"
    __table_args__ = (
        UniqueConstraint("model_id", "data_split", name="uq_model_metrics_model_split"),
        {"schema": "gas_forecast"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    model_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("gas_forecast.ml_models.id", ondelete="CASCADE"),
        nullable=False,
    )
    data_split: Mapped[str] = mapped_column(String(16), nullable=False)
    mae: Mapped[float | None] = mapped_column(Numeric(18, 6))
    rmse: Mapped[float | None] = mapped_column(Numeric(18, 6))
    mape: Mapped[float | None] = mapped_column(Numeric(12, 6))
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ForecastRun(Base):
    __tablename__ = "forecast_runs"
    __table_args__ = ({"schema": "gas_forecast"},)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    model_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("gas_forecast.ml_models.id", ondelete="SET NULL")
    )
    requested_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("gas_forecast.app_users.id", ondelete="SET NULL")
    )
    horizon_days: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    input_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSON_VALUE, nullable=False, server_default=text("'{}'")
    )
    error_message: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ZoneForecast(Base):
    __tablename__ = "zone_forecasts"
    __table_args__ = (
        UniqueConstraint(
            "forecast_run_id", "zone_id", "target_date", name="uq_zone_forecast_run_zone_date"
        ),
        {"schema": "gas_forecast"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    forecast_run_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("gas_forecast.forecast_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    zone_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("gas_forecast.gas_zones.id", ondelete="RESTRICT"),
        nullable=False,
    )
    target_date: Mapped[date] = mapped_column(Date, nullable=False)
    predicted_m3: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False)
    lower_m3: Mapped[float | None] = mapped_column(Numeric(18, 3))
    upper_m3: Mapped[float | None] = mapped_column(Numeric(18, 3))
    demand_change_pct: Mapped[float | None] = mapped_column(Numeric(10, 4))
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False)
    risk_basis: Mapped[str] = mapped_column(String(32), nullable=False)
    supply_capacity_m3: Mapped[float | None] = mapped_column(Numeric(18, 3))
    planned_supply_m3: Mapped[float | None] = mapped_column(Numeric(18, 3))
    estimated_shortfall_m3: Mapped[float | None] = mapped_column(Numeric(18, 3))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )