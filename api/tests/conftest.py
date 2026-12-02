import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import whypoint.models  # noqa: F401  (register tables on Base.metadata)
from whypoint.core.db import Base, get_session
from whypoint.main import app


@pytest.fixture
def engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine):
    with Session(engine) as s:
        yield s


@pytest.fixture
def client(engine):
    def override_get_session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = override_get_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def user_id() -> str:
    return "user-1"


@pytest.fixture
def other_user_id() -> str:
    return "user-2"


@pytest.fixture
def auth_as():
    from whypoint.core.auth import CurrentUser, get_current_user

    def _set(uid: str) -> None:
        app.dependency_overrides[get_current_user] = lambda: CurrentUser(id=uid)

    yield _set
    app.dependency_overrides.pop(get_current_user, None)
