from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import whypoint.models  # noqa: F401  (register tables on Base.metadata)
from whypoint.api.deps import get_dart_source, get_price_source
from whypoint.core.db import Base, get_session
from whypoint.judge.llm import LlmResult
from whypoint.main import app
from whypoint.sources.dart import DartError, Disclosure


class FakeLlm:
    """Deterministic LlmClient. `responses`: list of dict | Exception consumed in order, or a
    callable `(call) -> dict | Exception`. Records every call (model, system, user, schema)."""

    def __init__(self, responses=None):
        self.responses = responses if responses is not None else []
        self.calls: list[dict] = []

    def complete_json(self, *, model, system, user, schema, max_tokens=1024):
        call = {"model": model, "system": system, "user": user, "schema": schema}
        self.calls.append(call)
        if callable(self.responses):
            value = self.responses(call)
        else:
            value = self.responses[len(self.calls) - 1]
        if isinstance(value, Exception):
            raise value
        return LlmResult(value, 10, 5)


class FakePrices:
    """Deterministic PriceSource; records every call so tests can assert batching."""

    def __init__(self, prices: dict[str, int] | None = None):
        self.prices = prices or {}
        self.calls: list[list[str]] = []

    def latest_close(self, codes: list[str]) -> dict[str, int]:
        self.calls.append(list(codes))
        return {c: p for c, p in self.prices.items() if c in codes}


class FakeDart:
    """Deterministic DartSource: {corp_code: [Disclosure, ...] | DartError}; records every call."""

    def __init__(
        self,
        by_corp: dict[str, list[Disclosure] | DartError] | None = None,
        documents: dict[str, str | DartError] | None = None,
    ):
        self.by_corp = by_corp or {}
        self.documents = documents or {}
        self.calls: list[tuple[str, date, date]] = []
        self.document_calls: list[str] = []

    def disclosures(self, corp_code: str, start: date, end: date) -> list[Disclosure]:
        self.calls.append((corp_code, start, end))
        value = self.by_corp.get(corp_code, [])
        if isinstance(value, DartError):
            raise value
        return value

    def document_text(self, rcept_no: str) -> str:
        self.document_calls.append(rcept_no)
        value = self.documents.get(rcept_no, DartError("DART request failed"))
        if isinstance(value, DartError):
            raise value
        return value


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
    # Never let a test reach the real price source (network).
    app.dependency_overrides[get_price_source] = lambda: FakePrices()
    # Same for DART: tests that need data override this again.
    app.dependency_overrides[get_dart_source] = lambda: FakeDart({})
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
