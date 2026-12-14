from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, UploadFile, status
from sqlalchemy import select

from app.api.deps import AdminUser, SessionDep
from app.models.consumption import ConsumptionImport, ConsumptionImportError
from app.schemas.consumption import (
    ConsumptionImportErrorRead,
    ConsumptionImportRead,
    ConsumptionImportSummary,
)
from app.services.consumption_import import MAX_IMPORT_BYTES, import_consumption_file

router = APIRouter(prefix="/imports", tags=["consumption imports"])


@router.post(
    "/consumption",
    response_model=ConsumptionImportSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Import historical consumption CSV/XLSX (admin only)",
)
async def upload_consumption(
    file: UploadFile,
    session: SessionDep,
    admin: AdminUser,
    data_kind: Literal["actual", "demo"] = "actual",
) -> ConsumptionImportSummary:
    filename = file.filename or "consumption.csv"
    content = await file.read(MAX_IMPORT_BYTES + 1)
    if len(content) > MAX_IMPORT_BYTES:
        raise HTTPException(status_code=413, detail="Upload exceeds 20 MiB")
    try:
        batch, errors = import_consumption_file(
            session, admin.id, filename, content, data_kind
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return ConsumptionImportSummary(
        id=batch.id,
        status=batch.status,
        data_kind=data_kind,
        rows_total=batch.rows_total,
        rows_imported=batch.rows_imported,
        rows_rejected=batch.rows_rejected,
        errors=[ConsumptionImportErrorRead.model_validate(error) for error in errors],
    )


@router.get("", response_model=list[ConsumptionImportRead])
def list_imports(session: SessionDep, _: AdminUser) -> list[ConsumptionImport]:
    statement = select(ConsumptionImport).order_by(ConsumptionImport.created_at.desc()).limit(100)
    return list(session.scalars(statement))


@router.get("/{import_id}/errors", response_model=list[ConsumptionImportErrorRead])
def list_import_errors(
    import_id: UUID,
    session: SessionDep,
    _: AdminUser,
) -> list[ConsumptionImportError]:
    if session.get(ConsumptionImport, import_id) is None:
        raise HTTPException(status_code=404, detail="Import batch not found")
    statement = select(ConsumptionImportError).where(
        ConsumptionImportError.import_id == import_id
    ).order_by(ConsumptionImportError.row_number)
    return list(session.scalars(statement))