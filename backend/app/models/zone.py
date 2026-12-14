from datetime import date, datetime
from uuid import UUID, uuid4

from geoalchemy2 import Geometry
from geoalchemy2.elements import WKBElement
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.db.base import Base


class GasZone(Base):
    __tablename__ = "gas_zones"
    __table_args__ = (
        ForeignKeyConstraint(
            ["district_id", "region_id"],
            ["gas_forecast.districts.id", "gas_forecast.districts.region_id"],
            ondelete="RESTRICT",
            name="fk_gas_zones_district_region",
        ),
        CheckConstraint("ST_IsValid(boundary)", name="zone_boundary_valid"),
        {"schema": "gas_forecast"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    region_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("gas_forecast.regions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    district_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    boundary: Mapped[WKBElement] = mapped_column(
        Geometry("MULTIPOLYGON", srid=4326), nullable=False
    )
    center_point: Mapped[WKBElement | None] = mapped_column(Geometry("POINT", srid=4326))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    statistics: Mapped[list["ZoneStatistics"]] = relationship(
        back_populates="zone",
        cascade="all, delete-orphan",
        order_by="ZoneStatistics.effective_on.desc()",
    )
    weather_points: Mapped[list["WeatherPoint"]] = relationship(
        back_populates="zone", cascade="all, delete-orphan", order_by="WeatherPoint.code"
    )


class ZoneStatistics(Base):
    __tablename__ = "zone_statistics"
    __table_args__ = (
        UniqueConstraint("zone_id", "effective_on", name="uq_zone_statistics_effective"),
        CheckConstraint("population IS NULL OR population >= 0", name="population_nonnegative"),
        CheckConstraint("households IS NULL OR households >= 0", name="households_nonnegative"),
        CheckConstraint(
            "industrial_facilities IS NULL OR industrial_facilities >= 0",
            name="facilities_nonnegative",
        ),
        {"schema": "gas_forecast"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    zone_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("gas_forecast.gas_zones.id", ondelete="CASCADE"),
        nullable=False,
    )
    effective_on: Mapped[date] = mapped_column(Date, nullable=False)
    population: Mapped[int | None] = mapped_column(Integer)
    households: Mapped[int | None] = mapped_column(Integer)
    industrial_facilities: Mapped[int | None] = mapped_column(Integer)
    supply_capacity_m3_day: Mapped[float | None] = mapped_column(Numeric(18, 3))
    source: Mapped[str] = mapped_column(String(64), nullable=False, server_default=text("'admin'"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    zone: Mapped[GasZone] = relationship(back_populates="statistics")


class WeatherPoint(Base):
    __tablename__ = "weather_points"
    __table_args__ = (
        UniqueConstraint("zone_id", "code", name="uq_weather_point_zone_code"),
        CheckConstraint("weight > 0", name="weather_point_weight_positive"),
        {"schema": "gas_forecast"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    zone_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("gas_forecast.gas_zones.id", ondelete="CASCADE"),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String(16), nullable=False)
    location: Mapped[WKBElement] = mapped_column(Geometry("POINT", srid=4326), nullable=False)
    weight: Mapped[float] = mapped_column(Numeric(10, 6), nullable=False, server_default=text("1"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    zone: Mapped[GasZone] = relationship(back_populates="weather_points")