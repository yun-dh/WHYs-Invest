from datetime import date

import pytest
from sqlalchemy import func, select

from whypoint.holdings.calc import avg_cost
from whypoint.holdings.service import (
    InvalidTrade,
    NotFound,
    delete_position,
    record_buy,
    record_sell,
    trade_rows,
)
from whypoint.models import Position, ReasonCard, SellReview, SellRule, Stock, Trade

D1 = date(2026, 1, 1)
D2 = date(2026, 1, 31)


@pytest.fixture(autouse=True)
def stocks(session):
    session.add_all(
        [
            Stock(code="005930", name="삼성전자", market="KOSPI"),
            Stock(code="000660", name="SK하이닉스", market="KOSPI"),
        ]
    )
    session.commit()


def count(session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


def test_record_buy_creates_position(session, user_id):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    assert position.status == "open"
    assert position.opened_at == D1
    assert position.user_id == user_id
    assert [(t.side, t.price, t.qty) for t in position.trades] == [("buy", 1000, 10)]


def test_second_buy_same_stock_adds_to_open_position(session, user_id):
    first = record_buy(session, user_id, "005930", D1, 1000, 10)
    second = record_buy(session, user_id, "005930", D2, 2000, 10)
    assert second.id == first.id
    assert count(session, Position) == 1
    assert count(session, Trade) == 2


def test_earlier_dated_buy_moves_opened_at_back(session, user_id):
    record_buy(session, user_id, "005930", D2, 1000, 10)
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    assert position.opened_at == D1


def test_buy_unknown_stock_raises_notfound(session, user_id):
    with pytest.raises(NotFound):
        record_buy(session, user_id, "999999", D1, 1000, 10)
    assert count(session, Position) == 0


@pytest.mark.parametrize("price,qty", [(0, 10), (-1, 10), (1000, 0), (1000, -5)])
def test_buy_nonpositive_price_or_qty_raises(session, user_id, price, qty):
    with pytest.raises(InvalidTrade):
        record_buy(session, user_id, "005930", D1, price, qty)
    assert count(session, Position) == 0


def test_sell_more_than_held_raises_and_changes_nothing(session, user_id):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    with pytest.raises(InvalidTrade):
        record_sell(session, user_id, position.id, D2, 1100, 11, "other")
    session.expire_all()
    assert count(session, Trade) == 1
    assert session.get(Position, position.id).status == "open"
    assert count(session, SellReview) == 0


@pytest.mark.parametrize("price,qty", [(0, 5), (-1, 5), (1100, 0), (1100, -1)])
def test_sell_nonpositive_price_or_qty_raises(session, user_id, price, qty):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    with pytest.raises(InvalidTrade):
        record_sell(session, user_id, position.id, D2, price, qty, "other")
    assert count(session, Trade) == 1


def test_sell_before_first_buy_date_raises(session, user_id):
    position = record_buy(session, user_id, "005930", D2, 1000, 10)
    with pytest.raises(InvalidTrade):
        record_sell(session, user_id, position.id, D1, 1100, 5, "other")
    assert count(session, Trade) == 1


def test_sell_with_unknown_reason_raises(session, user_id):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    with pytest.raises(InvalidTrade):
        record_sell(session, user_id, position.id, D2, 1100, 5, "because")
    assert count(session, Trade) == 1


def test_partial_sell_keeps_position_open_without_review(session, user_id):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    record_sell(session, user_id, position.id, D2, 1100, 4, "need_cash")
    session.expire_all()
    assert session.get(Position, position.id).status == "open"
    assert count(session, SellReview) == 0


def test_full_sell_closes_and_creates_review(session, user_id):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    session.add(SellRule(position_id=position.id, target_price=1100, notify_on_weaken=True))
    session.commit()

    closed = record_sell(session, user_id, position.id, D2, 1100, 10, "target_hit")

    assert closed.status == "closed"
    assert closed.closed_at == D2
    review = closed.sell_review
    assert review.sell_reason == "target_hit"
    assert review.followed_rule is True
    assert review.return_pct == pytest.approx(10.0)
    assert review.holding_days == 30


def test_review_uses_the_reason_of_the_final_sale(session, user_id):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    record_sell(session, user_id, position.id, D1, 1000, 4, "need_cash")
    closed = record_sell(session, user_id, position.id, D2, 1000, 6, "other")
    assert closed.sell_review.sell_reason == "other"
    assert closed.sell_review.followed_rule is False


def test_rebuy_after_close_creates_new_position(session, user_id):
    old = record_buy(session, user_id, "005930", D1, 1000, 10)
    record_sell(session, user_id, old.id, D2, 1100, 10, "other")
    new = record_buy(session, user_id, "005930", D2, 1200, 5)
    assert new.id != old.id
    assert new.status == "open"
    session.expire_all()
    assert session.get(Position, old.id).status == "closed"
    assert [t.side for t in session.get(Position, old.id).trades] == ["buy", "sell"]


def test_sell_other_users_position_raises_notfound(session, user_id, other_user_id):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    with pytest.raises(NotFound):
        record_sell(session, other_user_id, position.id, D2, 1100, 5, "other")
    assert count(session, Trade) == 1


def test_sell_unknown_position_raises_notfound(session, user_id):
    with pytest.raises(NotFound):
        record_sell(session, user_id, "nope", D2, 1100, 5, "other")


def test_delete_position_removes_children(session, user_id):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    session.add(ReasonCard(position_id=position.id, version=1, types=["theme"], keywords=[]))
    session.add(SellRule(position_id=position.id, target_price=1100))
    session.commit()
    record_sell(session, user_id, position.id, D2, 1100, 10, "target_hit")

    delete_position(session, user_id, position.id)

    for model in (Position, Trade, ReasonCard, SellRule, SellReview):
        assert count(session, model) == 0


def test_delete_other_users_position_raises_and_keeps_data(session, user_id, other_user_id):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    with pytest.raises(NotFound):
        delete_position(session, other_user_id, position.id)
    assert count(session, Position) == 1


def test_backdated_sell_exceeding_holdings_at_that_date_is_rejected(session, user_id):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    record_buy(session, user_id, "005930", date(2026, 3, 1), 2000, 10)
    with pytest.raises(InvalidTrade):
        record_sell(session, user_id, position.id, date(2026, 2, 1), 1500, 15, "other")
    session.expire_all()
    assert count(session, Trade) == 2


def test_backdated_sell_within_holdings_at_that_date_keeps_the_cost_basis_sound(
    session, user_id
):
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    record_buy(session, user_id, "005930", date(2026, 3, 1), 2000, 10)
    record_sell(session, user_id, position.id, date(2026, 2, 1), 1500, 10, "other")
    session.expire_all()
    rows = trade_rows(session.get(Position, position.id))
    assert avg_cost(rows) == 2000.0
