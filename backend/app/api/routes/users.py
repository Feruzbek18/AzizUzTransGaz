from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUser, CurrentUser, SessionDep
from app.core.security import hash_password
from app.models.user import User
from app.schemas.user import UserActiveUpdate, UserCreate, UserRead

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserRead], summary="List users (admin only)")
def list_users(session: SessionDep, _: AdminUser) -> list[User]:
    return list(session.scalars(select(User).order_by(User.email)))


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(payload: UserCreate, session: SessionDep, _: AdminUser) -> User:
    user = User(
        email=str(payload.email).strip().lower(),
        password_hash=hash_password(payload.password),
        role=payload.role,
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409, detail="A user with this email already exists"
        ) from None
    session.refresh(user)
    return user


@router.patch("/{user_id}/active", response_model=UserRead, summary="Change user active status")
def set_user_active(
    user_id: UUID,
    payload: UserActiveUpdate,
    session: SessionDep,
    _: AdminUser,
    actor: CurrentUser,
) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if actor.id == user.id and not payload.is_active:
        raise HTTPException(status_code=400, detail="Administrators cannot deactivate themselves")
    user.is_active = payload.is_active
    session.commit()
    session.refresh(user)
    return user