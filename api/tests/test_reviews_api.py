from datetime import date

import pytest

from whypoint.holdings.service import record_buy, record_sell
from whypoint.models import SellRule, Stock
from whypoint.reasons.service import add_reason_version

D1 = date(2026, 1, 1)
D2 = date(2026, 1, 31)


@pytest.fixture(autouse=True)
def stocks(session):
    session.add_all(
        [
            Stock(code="005930", name="삼성전자", market="KOSPI"),
            Stock(code="000660", name="SK하이닉스", market="KOSPI"),
            Stock(code="035420", name="NAVER", market="KOSPI"),
        ]
    )
    session.commit()


def closed_trade(session, user_id, code, types, sell_price, sell_reason, rule_target=None):
    position = record_buy(session, user_id, code, D1, 1000, 10)
    if types:
        add_reason_version(session, user_id, position.id, types, None, None)
    if rule_target:
        session.add(SellRule(position_id=position.id, target_price=rule_target))
        session.commit()
    return record_sell(session, user_id, position.id, D2, sell_price, 10, sell_reason)


def test_summary_counts_by_type_and_followed_rate(client, auth_as, session, user_id):
    auth_as(user_id)
    closed_trade(session, user_id, "005930", ["earnings", "theme"], 1100, "target_hit", 1100)
    closed_trade(session, user_id, "000660", ["theme"], 900, "other")
    closed_trade(session, user_id, "035420", None, 1000, "need_cash")

    body = client.get("/reviews/summary").json()

    assert body["review_count"] == 3
    assert body["followed_rate"] == pytest.approx(1 / 3)
    stats = {s["type"]: s for s in body["by_reason_type"]}
    assert [s["type"] for s in body["by_reason_type"]] == ["theme", "earnings", "none"]
    assert stats["theme"]["count"] == 2
    assert stats["theme"]["avg_return_pct"] == pytest.approx(0.0)
    assert stats["theme"]["avg_holding_days"] == pytest.approx(30.0)
    assert stats["earnings"]["count"] == 1
    assert stats["earnings"]["avg_return_pct"] == pytest.approx(10.0)
    assert stats["none"]["count"] == 1


def test_summary_when_nothing_is_closed(client, auth_as, session, user_id):
    auth_as(user_id)
    record_buy(session, user_id, "005930", D1, 1000, 10)  # still open
    assert client.get("/reviews/summary").json() == {
        "review_count": 0,
        "followed_rate": None,
        "by_reason_type": [],
    }


def test_summary_is_scoped_to_the_user(client, auth_as, session, user_id, other_user_id):
    closed_trade(session, other_user_id, "005930", ["theme"], 1100, "other")
    auth_as(user_id)
    assert client.get("/reviews/summary").json()["review_count"] == 0


def test_summary_requires_auth(client):
    assert client.get("/reviews/summary").status_code == 401
