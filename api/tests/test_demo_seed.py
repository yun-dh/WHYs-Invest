import json
from datetime import date
from pathlib import Path

import pytest

from tests.test_demo_users import auth_anon  # noqa: F401  (fixture)
from tests.test_push_send import Fake
from whypoint.alerts.push import send_pending_pushes
from whypoint.demo.seed import DEMO_WEAKEN
from whypoint.holdings.calc import (
    SellRuleRow,
    TradeRow,
    followed_rule,
    holding_days,
    realized_return_pct,
)
from whypoint.judge.verify import quote_verified
from whypoint.models import Alert, DemoUser, Position, SellReview, Stock

UID = "anon-1"


@pytest.fixture(autouse=True)
def stocks(session):
    for code, name in [
        ("373220", "LG에너지솔루션"),
        ("005930", "삼성전자"),
        ("005380", "현대차"),
        ("035420", "NAVER"),
    ]:
        session.add(Stock(code=code, name=name, market="KOSPI"))
    session.commit()


def test_non_anonymous_forbidden(client, session, auth_as):
    auth_as("real")
    assert client.post("/demo/seed").status_code == 403
    assert session.query(Position).count() == 0
    assert session.query(DemoUser).count() == 0


def test_seed_contents(client, auth_anon):  # noqa: F811
    auth_anon(UID)
    assert client.post("/demo/seed").json() == {"seeded": True}

    positions = client.get("/positions").json()
    assert {p["stock_code"] for p in positions} == {"373220", "005930"}
    assert next(p for p in positions if p["stock_code"] == "373220")["reason_status"] == "review"

    alerts = client.get("/alerts").json()
    (weaken,) = [a for a in alerts if a["kind"] == "reason_weaken"]
    for key in ("quote", "url", "title"):
        assert weaken[key] == DEMO_WEAKEN[key]
    assert weaken["user_action"] is None
    assert any(a["kind"] in ("chart", "price_target") for a in alerts)

    assert client.get("/reviews/summary").json()["review_count"] == 2


def test_seed_twice_creates_one_set(client, session, auth_anon):  # noqa: F811
    auth_anon(UID)
    assert client.post("/demo/seed").json() == {"seeded": True}
    counts = (session.query(Position).count(), session.query(Alert).count())
    assert client.post("/demo/seed").json() == {"seeded": False}
    session.expire_all()
    assert (session.query(Position).count(), session.query(Alert).count()) == counts


def test_seeded_alerts_are_not_pushed(client, session, auth_anon):  # noqa: F811
    auth_anon(UID)
    client.post("/demo/seed")
    sender = Fake()
    send_pending_pushes(session, sender)
    assert sender.sent == []
    assert all(a.pushed_at is not None for a in session.query(Alert))


def test_demo_quote_in_eval_body():
    path = Path(__file__).parents[2] / "eval" / "data" / "draft-B.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    body = next(r["body"] for r in rows if r["id"] == "dev-B-001")
    assert quote_verified(DEMO_WEAKEN["quote"], body)


def test_sell_reviews_match_calc(client, session, auth_anon):  # noqa: F811
    auth_anon(UID)
    client.post("/demo/seed")
    reviews = session.query(SellReview).all()
    assert len(reviews) == 2
    for review in reviews:
        p = review.position
        rows = [TradeRow(t.side, t.traded_at, t.price, t.qty) for t in p.trades]
        rule = SellRuleRow(p.sell_rule.target_price, p.sell_rule.stop_price, True)
        assert review.return_pct == realized_return_pct(rows)
        assert review.holding_days == holding_days(rows)
        assert review.followed_rule == followed_rule(review.sell_reason, rows[-1].price, rule)
    target = next(r for r in reviews if r.sell_reason == "target_hit")
    assert target.followed_rule is True
    assert date.today() > target.position.closed_at
