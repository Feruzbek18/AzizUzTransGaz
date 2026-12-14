import hashlib
import math
import re
import unicodedata
from datetime import UTC, date, datetime
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.consumption import (
    ConsumptionImport,
    ConsumptionImportError,
    DailyConsumption,
)
from app.models.zone import GasZone

MAX_IMPORT_BYTES = 20 * 1024 * 1024
MAX_IMPORT_ROWS = 100_000
HEADER_ALIASES = {
    "date": "consumption_date",
    "sana": "consumption_date",
    "consumption_date": "consumption_date",
    "zone_code": "zone_code",
    "geozona_kodi": "zone_code",
    "geozona_code": "zone_code",
    "total_m3": "total_m3",
    "umumiy_istemol": "total_m3",
    "umumiy_iste_mol": "total_m3",
    "gaz_istemoli": "total_m3",
    "gaz_istemoli_kub_metr": "total_m3",
    "gaz_iste_moli_kub_metr": "total_m3",
    "gaz_sarfi_m3": "total_m3",
    "household_m3": "household_m3",
    "aholi_istemoli": "household_m3",
    "aholi_iste_moli": "household_m3",
    "industrial_m3": "industrial_m3",
    "sanoat_istemoli": "industrial_m3",
    "sanoat_iste_moli": "industrial_m3",
    "commercial_m3": "commercial_m3",
    "tijorat_istemoli": "commercial_m3",
    "tijorat_iste_moli": "commercial_m3",
}
OPTIONAL_COLUMNS = ("household_m3", "industrial_m3", "commercial_m3")


def _normalize_header(value: Any) -> str:
    ascii_value = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", ascii_value.casefold()).strip("_")


def normalize_frame(frame: pd.DataFrame) -> pd.DataFrame:
    renamed: dict[Any, str] = {}
    for column in frame.columns:
        key = _normalize_header(column)
        renamed[column] = HEADER_ALIASES.get(key, key)
    normalized = frame.rename(columns=renamed)
    if normalized.columns.duplicated().any():
        raise ValueError("File contains duplicate columns after header normalization")
    return normalized


def read_consumption_frame(filename: str, content: bytes) -> pd.DataFrame:
    suffix = Path(filename).suffix.casefold()
    try:
        if suffix == ".csv":
            frame = pd.read_csv(BytesIO(content), sep=None, engine="python")
        elif suffix in {".xlsx", ".xlsm"}:
            frame = pd.read_excel(BytesIO(content), engine="openpyxl")
        else:
            raise ValueError("Only .csv, .xlsx, and .xlsm files are supported")
    except (pd.errors.ParserError, pd.errors.EmptyDataError, OSError, ValueError) as error:
        raise ValueError(f"Could not read the file: {error}") from error
    if len(frame.index) > MAX_IMPORT_ROWS:
        raise ValueError(f"A maximum of {MAX_IMPORT_ROWS} rows may be imported")
    return normalize_frame(frame)


def _number(value: Any, field: str) -> float | None:
    if value is None or pd.isna(value) or str(value).strip() == "":
        return None
    text_value = str(value).strip().replace(" ", "")
    if "," in text_value and "." not in text_value:
        text_value = text_value.replace(",", ".")
    try:
        number = float(text_value)
    except ValueError as error:
        raise ValueError(f"{field} must be a number") from error
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"{field} must be a finite non-negative number")
    return number


def _safe_payload(row: pd.Series) -> dict[str, str | None]:
    payload: dict[str, str | None] = {}
    for key, value in row.items():
        payload[str(key)] = None if pd.isna(value) else str(value)
    return payload


def validate_consumption_frame(
    frame: pd.DataFrame,
    zone_ids_by_code: dict[str, UUID],
    existing_keys: set[tuple[UUID, date]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    required = {"consumption_date", "zone_code"}
    if "total_m3" not in frame.columns and not set(OPTIONAL_COLUMNS).issubset(frame.columns):
        required.add("total_m3")
    missing = sorted(required - set(frame.columns))
    if missing:
        return [], [
            {
                "row_number": 1,
                "error_code": "missing_columns",
                "message": f"Missing required columns: {', '.join(missing)}",
                "row_payload": {},
            }
        ]

    valid_rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    seen_keys = set(existing_keys)
    for index, row in frame.iterrows():
        payload = _safe_payload(row)
        row_number = (
            int(index) + 2 if isinstance(index, (int, float)) else len(valid_rows) + len(errors) + 2
        )
        try:
            zone_code = str(row.get("zone_code", "")).strip().upper()
            zone_id = zone_ids_by_code.get(zone_code)
            if zone_id is None:
                raise ValueError(f"Unknown geozone code: {zone_code or '(empty)'}")
            parsed_date = pd.to_datetime(
                row.get("consumption_date"), dayfirst=True, errors="coerce"
            )
            if pd.isna(parsed_date):
                raise ValueError("Date is missing or invalid")
            consumption_date = parsed_date.date()

            category_values = {
                field: _number(row.get(field), field) if field in frame.columns else None
                for field in OPTIONAL_COLUMNS
            }
            total_m3 = (
                _number(row.get("total_m3"), "total_m3") if "total_m3" in frame.columns else None
            )
            if total_m3 is None:
                if all(value is not None for value in category_values.values()):
                    total_m3 = sum(value for value in category_values.values() if value is not None)
                else:
                    raise ValueError(
                        "total_m3 is missing and cannot be calculated from all categories"
                    )
            key = (zone_id, consumption_date)
            if key in seen_keys:
                raise ValueError("Duplicate geozone/date record")
            seen_keys.add(key)
            valid_rows.append(
                {
                    "zone_id": zone_id,
                    "consumption_date": consumption_date,
                    "household_m3": category_values["household_m3"],
                    "industrial_m3": category_values["industrial_m3"],
                    "commercial_m3": category_values["commercial_m3"],
                    "total_m3": total_m3,
                }
            )
        except (TypeError, ValueError) as error:
            errors.append(
                {
                    "row_number": row_number,
                    "error_code": "invalid_row",
                    "message": str(error)[:512],
                    "row_payload": payload,
                }
            )
    return valid_rows, errors


def import_consumption_file(
    session: Session,
    uploaded_by: UUID,
    filename: str,
    content: bytes,
    data_kind: str,
) -> tuple[ConsumptionImport, list[ConsumptionImportError]]:
    if data_kind not in {"actual", "demo"}:
        raise ValueError("data_kind must be 'actual' or 'demo'")
    if len(content) > MAX_IMPORT_BYTES:
        raise ValueError("Upload exceeds 20 MiB")
    frame = read_consumption_frame(filename, content)
    batch_id = uuid4()
    suffix = Path(filename).suffix.casefold()
    storage_key = f"imports/{batch_id}{suffix}"
    storage_path = Path(get_settings().storage_dir) / storage_key
    storage_path.parent.mkdir(parents=True, exist_ok=True)
    storage_path.write_bytes(content)

    batch = ConsumptionImport(
        id=batch_id,
        uploaded_by=uploaded_by,
        original_filename=Path(filename).name[:255],
        storage_key=storage_key,
        file_sha256=hashlib.sha256(content).hexdigest(),
        status="validating",
        rows_total=len(frame.index),
    )
    session.add(batch)
    session.flush()

    zone_ids_by_code = {
        code.upper(): zone_id
        for code, zone_id in session.execute(
            select(GasZone.code, GasZone.id).where(GasZone.is_active)
        ).all()
    }
    existing_keys: set[tuple[UUID, date]] = set()
    if zone_ids_by_code and len(frame.index) > 0 and "consumption_date" in frame.columns:
        dates = pd.to_datetime(frame["consumption_date"], dayfirst=True, errors="coerce").dropna()
        if not dates.empty:
            existing_keys = {
                (zone_id, consumption_date)
                for zone_id, consumption_date in session.execute(
                    select(DailyConsumption.zone_id, DailyConsumption.consumption_date).where(
                        DailyConsumption.zone_id.in_(set(zone_ids_by_code.values())),
                        DailyConsumption.data_kind == data_kind,
                        DailyConsumption.consumption_date.between(
                            dates.min().date(), dates.max().date()
                        ),
                    )
                ).all()
            }

    valid_rows, error_rows = validate_consumption_frame(frame, zone_ids_by_code, existing_keys)
    session.add_all(
        [
            DailyConsumption(
                import_id=batch.id,
                data_kind=data_kind,
                source_label=f"import:{batch.id}",
                **row,
            )
            for row in valid_rows
        ]
    )
    errors = [ConsumptionImportError(import_id=batch.id, **error) for error in error_rows]
    session.add_all(errors)
    batch.rows_imported = len(valid_rows)
    batch.rows_rejected = len(error_rows)
    batch.status = (
        "failed" if not valid_rows else "completed_with_errors" if error_rows else "completed"
    )
    batch.finished_at = datetime.now(UTC)
    session.commit()
    session.refresh(batch)
    return batch, errors
