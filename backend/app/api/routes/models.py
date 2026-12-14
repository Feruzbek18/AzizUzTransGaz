from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, status
from sqlalchemy import select

from app.api.deps import AdminUser, CurrentUser, SessionDep
from app.models.forecasting import MLModel, ModelMetric, ModelRun
from app.schemas.forecasting import ModelRead, ModelRunAccepted, ModelRunRead, ModelTrainRequest
from app.services.forecasting.ml import train_and_store_model

router = APIRouter(prefix="/models", tags=["machine learning"])


@router.post("/train", response_model=ModelRunAccepted, status_code=status.HTTP_202_ACCEPTED)
def queue_model_training(
    payload: ModelTrainRequest,
    background_tasks: BackgroundTasks,
    session: SessionDep,
    admin: AdminUser,
) -> ModelRunAccepted:
    run = ModelRun(
        requested_by=admin.id,
        status="queued",
        configuration={"zone_id": str(payload.zone_id) if payload.zone_id else None},
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    background_tasks.add_task(train_and_store_model, run.id, admin.id, payload.zone_id)
    return ModelRunAccepted(run_id=run.id, status=run.status)


@router.get("/runs", response_model=list[ModelRunRead])
def list_model_runs(session: SessionDep, _: AdminUser) -> list[ModelRun]:
    statement = select(ModelRun).order_by(ModelRun.created_at.desc()).limit(50)
    return list(session.scalars(statement))


@router.get("", response_model=list[ModelRead])
def list_models(session: SessionDep, _: CurrentUser) -> list[ModelRead]:
    models = session.scalars(select(MLModel).order_by(MLModel.trained_at.desc()).limit(100)).all()
    result = []
    for model in models:
        metrics = session.scalar(
            select(ModelMetric).where(
                ModelMetric.model_id == model.id,
                ModelMetric.data_split == "test",
            )
        )
        result.append(
            ModelRead(
                id=model.id,
                name=model.name,
                version=model.version,
                zone_id=model.zone_id,
                algorithm=model.algorithm,
                is_active=model.is_active,
                trained_at=model.trained_at,
                training_started_on=model.training_started_on,
                training_ended_on=model.training_ended_on,
                test_mae=float(metrics.mae) if metrics and metrics.mae is not None else None,
                test_rmse=float(metrics.rmse) if metrics and metrics.rmse is not None else None,
                test_mape=float(metrics.mape) if metrics and metrics.mape is not None else None,
            )
        )
    return result


@router.get("/runs/{run_id}", response_model=ModelRunRead)
def get_model_run(run_id: UUID, session: SessionDep, _: AdminUser) -> ModelRun:
    run = session.get(ModelRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Model run not found")
    return run