from datetime import date

import pytest
from sqlalchemy import func, select

from whypoint.holdings.service import NotFound, record_buy, record_sell, undo_last_trade
from whypoint.models import Position, SellReview, Stock, Trade

D1 = date(2026, 1, 1)
D2 = date(2026, 1, 31)


@pytest.fixture(autouse=True)
def stocks(session):
    session.add(Stock(code="005930", name="삼성전자", market="KOSPI"))
    session.commit()


def count(session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


def test_undoing_a_partial_sell_restores_the_holding(session, user_id):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    record_sell(session, user_id, position.id, D2, 1100, 4, "need_cash")

    result = undo_last_trade(session, user_id, position.id)

    assert [t.side for t in result.trades] == ["buy"]
    assert result.status == "open"


def test_undoing_the_closing_sell_reopens_the_position_and_drops_its_review(session, user_id):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    record_sell(session, user_id, position.id, D2, 1100, 10, "target_hit")
    assert count(session, SellReview) == 1

    result = undo_last_trade(session, user_id, position.id)

    assert result.status == "open"
    assert result.closed_at is None
    assert count(session, SellReview) == 0
    assert len(result.trades) == 1


def test_undoing_the_only_trade_deletes_the_position(session, user_id):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)

    assert undo_last_trade(session, user_id, position.id) is None

    assert count(session, Position) == 0
    assert count(session, Trade) == 0


def test_undoing_the_latest_buy_keeps_the_earlier_one(session, user_id):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    record_buy(session, user_id, "005930", D2, 2000, 10)

    result = undo_last_trade(session, user_id, position.id)

    assert [(t.price, t.qty) for t in result.trades] == [(1000, 10)]


def test_a_same_day_sell_is_undone_before_the_same_day_buy(session, user_id):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    record_sell(session, user_id, position.id, D1, 1100, 4, "other")

    result = undo_last_trade(session, user_id, position.id)

    assert [t.side for t in result.trades] == ["buy"]


def test_undo_on_someone_elses_position_is_notfound(session, user_id, other_user_id):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    with pytest.raises(NotFound):
        undo_last_trade(session, other_user_id, position.id)
    assert count(session, Trade) == 1


def test_api_undo_returns_the_updated_position_or_204(client, auth_as, session, user_id):
    auth_as(user_id)
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    record_buy(session, user_id, "005930", D2, 2000, 10)

    first = client.delete(f"/positions/{position.id}/trades/last")
    assert first.status_code == 200
    assert len(first.json()["trades"]) == 1

    second = client.delete(f"/positions/{position.id}/trades/last")
    assert second.status_code == 204
    assert client.get(f"/positions/{position.id}").status_code == 404


def test_api_undo_on_other_users_position_is_404(client, auth_as, session, user_id, other_user_id):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    auth_as(other_user_id)
    assert client.delete(f"/positions/{position.id}/trades/last").status_code == 404
