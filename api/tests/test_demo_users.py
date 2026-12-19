import logging
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from tests.conftest import FakeDart, FakeLlm
from tests.test_judge_service import make_position
from tests.test_pipeline import TODAY, FakeBars, bar, open_position
from whypoint.core.auth import CurrentUser, get_current_user
from whypoint.demo.seed import seed_demo
from whypoint.demo.users import cleanup_demo_users, ensure_demo_user, split_cleanup_targets
from whypoint.judge.service import enrich_pending, judge_pending
from whypoint.main import app
from whypoint.models import (
    Alert,
    DemoUser,
    Position,
    PriceSnapshot,
    PushSubscription,
    ReasonCard,
    SellReview,
    SellRule,
    Stock,
    Trade,
)
from whypoint.pipeline import run as run_module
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


def _counts(session, uid, pids):
    """Rows of every table for one user; children are keyed by the given position ids, so
    orphans left behind by a broken cascade are still counted."""
    own = [
        session.query(m).filter_by(user_id=uid).count()
        for m in (Position, PushSubscription, DemoUser, Alert)
    ]
    return own + [
        session.query(m).filter(m.position_id.in_(pids)).count()
        for m in (Trade, ReasonCard, SellRule, Alert, SellReview)
    ]


def test_cleanup_only_old_demo_users(session):
    for code, name in [("373220", "LG"), ("005380", "현대차"), ("035420", "NAVER")]:
        session.add(Stock(code=code, name=name, market="KOSPI"))
    session.commit()
    now = datetime.now(UTC)
    for uid, age in [("x", 25), ("y", 1)]:
        assert seed_demo(session, uid, TODAY)
        session.get(DemoUser, uid).created_at = now - timedelta(hours=age)
        session.add(
            PushSubscription(user_id=uid, endpoint=f"https://push/{uid}", p256dh="k", auth="a")
        )
    open_position(session, "z", "000660")
    session.commit()
    pids = {u: [p for (p,) in session.query(Position.id).filter_by(user_id=u)] for u in "xyz"}
    before_y, before_z = _counts(session, "y", pids["y"]), _counts(session, "z", pids["z"])
    assert all(n > 0 for n in _counts(session, "x", pids["x"])[:3])

    assert cleanup_demo_users(session, now) == 1
    session.commit()

    assert _counts(session, "x", pids["x"]) == [0] * 9
    assert _counts(session, "y", pids["y"]) == before_y
    assert _counts(session, "z", pids["z"]) == before_z
    assert cleanup_demo_users(session, now) == 0


def test_split_cleanup_targets():
    # "c" has no auth row (JWT outlived cleanup, then re-registered): must get full cleanup
    wipe, upgraded = split_cleanup_targets(["a", "b", "c"], {"b"})
    assert wipe == ["a", "c"]
    assert upgraded == ["b"]
    assert split_cleanup_targets(["a"], set()) == (["a"], [])


def test_cleanup_failure_keeps_earlier_steps(session, monkeypatch, caplog):
    def boom(*a, **k):
        raise RuntimeError("SECRET")

    monkeypatch.setattr(run_module, "cleanup_demo_users", boom)
    open_position(session, "real", "000660")
    bars = FakeBars({"000660": [bar(TODAY, 100)]})
    caplog.set_level(logging.INFO)
    result = run_pipeline(session, "evening", bars, TODAY)
    assert result.snapshots == 1 and result.demo_cleaned == 0
    assert session.query(PriceSnapshot).count() == 1
    assert "demo cleanup aborted: RuntimeError" in caplog.text
    assert "SECRET" not in caplog.text
