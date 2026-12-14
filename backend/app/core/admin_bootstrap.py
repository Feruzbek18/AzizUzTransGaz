from uuid import UUID

from pydantic import EmailStr, TypeAdapter
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.user import User

email_adapter = TypeAdapter(EmailStr)


def create_initial_admin(session: Session, email: str, password: str) -> UUID:
    normalized_email = str(email_adapter.validate_python(email)).strip().lower()
    if len(password) < 12 or len(password) > 128:
        raise ValueError("Password must be between 12 and 128 characters")

    if session.get_bind().dialect.name == "postgresql":
        session.execute(text("SELECT pg_advisory_xact_lock(734821906)"))

    existing_admin = session.scalar(select(User.id).where(User.role == "admin").limit(1))
    if existing_admin is not None:
        raise ValueError("An administrator already exists; bootstrap is disabled")

    admin = User(
        email=normalized_email,
        password_hash=hash_password(password),
        role="admin",
    )
    session.add(admin)
    session.commit()
    session.refresh(admin)
    return admin.id