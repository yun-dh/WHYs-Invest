from datetime import date, timedelta

import pytest

from whypoint.models import Alert, Position, PriceSnapshot, SellRule, Stock, Trade
from whypoint.pipeline.run import run_pipeline
from whypoint.sources.prices import Bar

TODAY = date(2026, 12, 4)
Y = date(2026, 12, 3)
BEFORE = Y - timedelta(days=1)


class FakeBars:
    def __init__(self, by_code):
        self.by_code = by_code
        self.calls = []

    def daily_bars(self, code, start):
        self.calls.append(code)
        return self.by_code.get(code, [])


def bar(d, close, low=None, high=None):
    high = close if high is None else high
    low = close if low is None else low
    return Bar(d, close, high, low, close)


def open_position(session, user, code, stop=None, target=None, status="open"):
    if session.get(Stock, code) is None:
        session.add(Stock(code=code, name=f"종목{code}", market="KOSPI"))
    position = Position(user_id=user, stock_code=code, status=status, opened_at=date(2026, 11, 1))
    position.trades.append(Trade(side="buy", traded_at=date(2026, 11, 1), price=100, qty=1))
    position.sell_rule = SellRule(target_price=target, stop_price=stop, notify_on_weaken=True)
    session.add(position)
    session.commit()
    return position


def test_morning_creates_alert_for_yesterdays_bar(session):
    p = open_position(session, "u1", "005930", stop=96)
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 95)]})
    result = run_pipeline(session, "morning", fake, TODAY)
    alert = session.query(Alert).one()
    assert (alert.position_id, alert.user_id, alert.kind, alert.basis, alert.trade_date) == (
        p.id,
        "u1",
        "price_stop",
        "close",
        Y,
    )
    assert alert.payload == {"threshold": 96, "observed": 95, "close": 95, "preset": None}
    assert result.alerts == 1


def test_morning_ignores_todays_bar(session):
    open_position(session, "u1", "005930", stop=96)
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 100), bar(TODAY, 90)]})
    assert run_pipeline(session, "morning", fake, TODAY).alerts == 0


def test_rerun_does_not_duplicate_alerts(session):
    open_position(session, "u1", "005930", stop=96)
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 95)]})
    run_pipeline(session, "morning", fake, TODAY)
    assert run_pipeline(session, "morning", fake, TODAY).alerts == 0
    assert session.query(Alert).count() == 1


def test_one_failed_code_does_not_stop_others(session):
    open_position(session, "u1", "000660", stop=96)
    open_position(session, "u1", "005930", stop=96)
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 95)]})
    result = run_pipeline(session, "morning", fake, TODAY)
    assert result.failed_codes == ["000660"]
    assert result.alerts == 1


def test_closed_positions_are_ignored(session):
    open_position(session, "u1", "005930", stop=96, status="closed")
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 95)]})
    assert run_pipeline(session, "morning", fake, TODAY).alerts == 0
    assert fake.calls == []


def test_evening_records_snapshot_including_today_and_makes_no_alerts(session):
    open_position(session, "u1", "005930", stop=96)
    fake = FakeBars({"005930": [bar(Y, 100), bar(TODAY, 90)]})
    result = run_pipeline(session, "evening", fake, TODAY)
    snap = session.query(PriceSnapshot).one()
    assert (snap.trade_date, snap.close, snap.run) == (TODAY, 90, "evening")
    assert result.alerts == 0
    assert session.query(Alert).count() == 0


def test_same_stock_held_by_two_users_is_fetched_once(session):
    open_position(session, "u1", "005930", stop=96)
    open_position(session, "u2", "005930", stop=96)
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 95)]})
    result = run_pipeline(session, "morning", fake, TODAY)
    assert fake.calls == ["005930"]
    assert result.alerts == 2
    assert session.query(PriceSnapshot).count() == 1


def test_position_without_sell_rule_gets_no_alert(session):
    p = open_position(session, "u1", "005930", stop=96)
    session.delete(p.sell_rule)
    session.commit()
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 95)]})
    assert run_pipeline(session, "morning", fake, TODAY).alerts == 0


def test_missed_morning_run_is_caught_up(session):
    # Stop first broken on 12/2; the 12/3 morning run never happened. 12/4 must still alert 12/2.
    open_position(session, "u1", "005930", stop=96)
    d1, d2 = date(2026, 12, 2), date(2026, 12, 3)
    fake = FakeBars({"005930": [bar(d1 - timedelta(days=1), 100), bar(d1, 95), bar(d2, 94)]})
    result = run_pipeline(session, "morning", fake, TODAY)
    assert [a.trade_date for a in session.query(Alert).all()] == [d1]
    assert result.alerts == 1


def test_catch_up_is_bounded_to_recent_trading_days(session):
    # A break 6 trading days back, still holding since, is outside the window: no alert.
    open_position(session, "u1", "005930", stop=96)
    start = date(2026, 11, 20)
    closes = [100, 95, 95, 95, 95, 95, 95, 95]
    fake = FakeBars({"005930": [bar(start + timedelta(days=i), c) for i, c in enumerate(closes)]})
    assert run_pipeline(session, "morning", fake, TODAY).alerts == 0


def test_unknown_mode_is_rejected(session):
    with pytest.raises(ValueError):
        run_pipeline(session, "noon", FakeBars({}), TODAY)
