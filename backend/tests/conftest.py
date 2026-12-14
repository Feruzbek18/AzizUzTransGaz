from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_session
from app.main import create_app
from app.models.region import District, Region
from app.models.user import User


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    ).execution_options(schema_translate_map={"gas_forecast": None})
    test_tables = [User.__table__, Region.__table__, District.__table__]
    Base.metadata.create_all(engine, tables=test_tables)
    test_sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_session() -> Generator[Session, None, None]:
        with test_sessions() as session:
            yield session

    application = create_app()
    application.dependency_overrides[get_session] = override_session
    with TestClient(application) as test_client:
        yield test_client
    application.dependency_overrides.clear()
    Base.metadata.drop_all(engine, tables=test_tables)
    engine.dispose()


@pytest.fixture
def seeded_user(client: TestClient):
    session_dependency = client.app.dependency_overrides[get_session]
    session_generator = session_dependency()
    session = next(session_generator)
    admin = User(
        email="admin@example.com",
        password_hash=hash_password("correct-horse-battery-staple"),
        role="admin",
    )
    member = User(
        email="member@example.com",
        password_hash=hash_password("another-correct-password"),
        role="user",
    )
    session.add_all([admin, member])
    session.commit()
    session.refresh(admin)
    session.refresh(member)
    result = {"admin": admin, "member": member}
    session_generator.close()
    return result


def token_for(client: TestClient, email: str, password: str) -> str:
    response = client.post(
        "/api/v1/auth/token",
        data={"username": email, "password": password},
    )
    assert response.status_code == 200
    return response.json()["access_token"]