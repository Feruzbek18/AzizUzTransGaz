from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CHAR,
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


class ConsumptionImport(Base):
    __tablename__ = "consumption_imports"
    __table_args__ = ({"schema": "gas_forecast"},)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    uploaded_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("gas_forecast.app_users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    file_sha256: Mapped[str | None] = mapped_column(CHAR(64))
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    rows_total: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    rows_imported: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    rows_rejected: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ConsumptionImportError(Base):
    __tablename__ = "consumption_import_errors"
    __table_args__ = ({"schema": "gas_forecast"},)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    import_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("gas_forecast.consumption_imports.id", ondelete="CASCADE"),
        nullable=False,
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    error_code: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(String(512), nullable=False)
    row_payload: Mapped[dict[str, Any]] = mapped_column(
        JSON_VALUE, nullable=False, server_default=text("'{}'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class DailyConsumption(Base):
    __tablename__ = "daily_consumption"
    __table_args__ = (
        UniqueConstraint(
            "zone_id", "consumption_date", "data_kind", name="uq_daily_consumption_zone_date_kind"
        ),
        {"schema": "gas_forecast"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    zone_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("gas_forecast.gas_zones.id", ondelete="RESTRICT"),
        nullable=False,
    )
    import_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("gas_forecast.consumption_imports.id", ondelete="SET NULL"),
    )
    consumption_date: Mapped[date] = mapped_column(Date, nullable=False)
    data_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    household_m3: Mapped[float | None] = mapped_column(Numeric(18, 3))
    industrial_m3: Mapped[float | None] = mapped_column(Numeric(18, 3))
    commercial_m3: Mapped[float | None] = mapped_column(Numeric(18, 3))
    total_m3: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False)
    source_label: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
