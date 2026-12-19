import pytest
from sqlalchemy.orm import Session

from tests.conftest import FakeDart, FakeLlm
from tests.test_judge_service import make_position
from tests.test_pipeline import TODAY, FakeBars, open_position
from whypoint.core.auth import CurrentUser, get_current_user
from whypoint.demo.users import ensure_demo_user
from whypoint.judge.service import enrich_pending, judge_pending
from whypoint.main import app
from whypoint.models import DemoUser, Stock
from whypoint.pipeline.run import run_pipeline

BUY = {"stock_code": "005930", "traded_at": "2026-01-01", "price": 1000, "qty": 10}
REASON = {"types": ["earnings"], "memo": "m", "source_title": None}


@pytest.fixture
def auth_anon():
    def _set(uid: str) -> None:
        app.dependency_overrides[get_current_user] = lambda: CurrentUser(id=uid, is_anonymous=True)

    yield _set
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture(autouse=True)
def stocks(session):
    session.add(Stock(code="005930", name="삼성전자", market="KOSPI"))
    session.commit()


def test_anonymous_buy_without_seed_is_excluded(client, session, auth_anon):
    auth_anon("anon-1")
    assert client.post("/positions/buy", json=BUY | {"reason": REASON}).status_code == 201
    assert [d.user_id for d in session.query(DemoUser)] == ["anon-1"]

    open_position(session, "real", "000660")
    bars, dart, llm = FakeBars({}), FakeDart({}), FakeLlm([])
    run_pipeline(session, "morning", bars, TODAY, dart, llm=llm)
    assert bars.calls == ["000660"]  # no daily_bars for the demo user's 005930
    assert dart.calls == [] and llm.calls == []


def test_real_user_not_registered(client, session, auth_as):
    auth_as("real")
    assert client.post("/positions/buy", json=BUY).status_code == 201
    assert session.query(DemoUser).count() == 0


def test_judge_skips_demo_positions(session):
    make_position(session, user="anon-1")
    session.add(DemoUser(user_id="anon-1"))
    session.commit()
    llm = FakeLlm([])
    enrich_pending(session, llm, "m")
    judge_pending(session, llm, "m", FakeDart({}), TODAY, 7, 8000)
    assert llm.calls == []


def test_ensure_demo_user_is_idempotent(session):
    first = ensure_demo_user(session, "anon-1")
    assert ensure_demo_user(session, "anon-1") is first
    session.commit()
    assert session.query(DemoUser).count() == 1


def test_ensure_demo_user_survives_lost_race(engine, session):
    session.add(Stock(code="999999", name="x", market="KOSPI"))  # pending work must survive
    real_get = session.get
    calls = []

    def racy_get(model, key):
        result = real_get(model, key)
        if not calls:  # first check sees no row; the other request inserts before our insert
            calls.append(1)
            with Session(engine) as other:
                other.add(DemoUser(user_id=key))
                other.commit()
        return result

    session.get = racy_get
    demo = ensure_demo_user(session, "anon-1")
    session.commit()
    assert demo.user_id == "anon-1"
    assert session.query(DemoUser).count() == 1
    assert session.get(Stock, "999999") is not None
