from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ConsumptionImportRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    original_filename: str
    status: str
    rows_total: int
    rows_imported: int
    rows_rejected: int
    created_at: datetime
    finished_at: datetime | None


class ConsumptionImportErrorRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    row_number: int
    error_code: str
    message: str
    row_payload: dict


class ConsumptionImportSummary(BaseModel):
    id: UUID
    status: str
    data_kind: Literal["actual", "demo"]
    rows_total: int
    rows_imported: int
    rows_rejected: int
    errors: list[ConsumptionImportErrorRead]