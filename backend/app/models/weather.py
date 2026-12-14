from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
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


class WeatherSyncRun(Base):
    __tablename__ = "weather_sync_runs"
    __table_args__ = ({"schema": "gas_forecast"},)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    provider: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default=text("'open-meteo'")
    )
    requested_for_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    points_requested: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    points_succeeded: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class WeatherObservation(Base):
    __tablename__ = "weather_observations"
    __table_args__ = (
        UniqueConstraint(
            "weather_point_id", "target_date", "source_kind", "fetched_at",
            name="uq_weather_observation_snapshot",
        ),
        {"schema": "gas_forecast"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    weather_point_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("gas_forecast.weather_points.id", ondelete="CASCADE"),
        nullable=False,
    )
    sync_run_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("gas_forecast.weather_sync_runs.id", ondelete="SET NULL"),
    )
    target_date: Mapped[date] = mapped_column(Date, nullable=False)
    source_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    forecast_issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    temperature_mean_c: Mapped[float | None] = mapped_column(Numeric(7, 3))
    temperature_min_c: Mapped[float | None] = mapped_column(Numeric(7, 3))
    temperature_max_c: Mapped[float | None] = mapped_column(Numeric(7, 3))
    wind_speed_max_ms: Mapped[float | None] = mapped_column(Numeric(7, 3))
    relative_humidity_mean_pct: Mapped[float | None] = mapped_column(Numeric(6, 3))
    precipitation_sum_mm: Mapped[float | None] = mapped_column(Numeric(9, 3))
    pressure_mean_hpa: Mapped[float | None] = mapped_column(Numeric(8, 3))
    raw_payload: Mapped[dict[str, Any]] = mapped_column(
        JSON_VALUE, nullable=False, server_default=text("'{}'")
    )


class ZoneWeatherDaily(Base):
    __tablename__ = "zone_weather_daily"
    __table_args__ = (
        UniqueConstraint(
            "zone_id", "target_date", "source_kind", "fetched_at",
            name="uq_zone_weather_daily_snapshot",
        ),
        {"schema": "gas_forecast"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    zone_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("gas_forecast.gas_zones.id", ondelete="CASCADE"),
        nullable=False,
    )
    target_date: Mapped[date] = mapped_column(Date, nullable=False)
    source_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    forecast_issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    point_count: Mapped[int] = mapped_column(Integer, nullable=False)
    temperature_mean_c: Mapped[float | None] = mapped_column(Numeric(7, 3))
    temperature_min_c: Mapped[float | None] = mapped_column(Numeric(7, 3))
    temperature_max_c: Mapped[float | None] = mapped_column(Numeric(7, 3))
    wind_speed_mean_ms: Mapped[float | None] = mapped_column(Numeric(7, 3))
    relative_humidity_mean_pct: Mapped[float | None] = mapped_column(Numeric(6, 3))
    precipitation_mean_mm: Mapped[float | None] = mapped_column(Numeric(9, 3))
    pressure_mean_hpa: Mapped[float | None] = mapped_column(Numeric(8, 3))
    aggregation_method: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )