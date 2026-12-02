from datetime import date

import pytest

from whypoint.holdings.calc import (
    ReviewRow,
    SellRuleRow,
    TradeRow,
    avg_cost,
    followed_rate,
    followed_rule,
    held_qty,
    holding_days,
    min_running_held,
    realized_return_pct,
    return_pct,
    summarize_reviews,
)


def buy(day: int, price: int, qty: int, month: int = 1) -> TradeRow:
    return TradeRow("buy", date(2026, month, day), price, qty)


def sell(day: int, price: int, qty: int, month: int = 1) -> TradeRow:
    return TradeRow("sell", date(2026, month, day), price, qty)


def test_avg_cost_moving_average():
    assert avg_cost([buy(1, 1000, 10), buy(2, 2000, 10)]) == 1500.0


def test_sell_does_not_change_avg_cost():
    trades = [buy(1, 1000, 10), buy(2, 2000, 10), sell(3, 5000, 5)]
    assert avg_cost(trades) == 1500.0
    assert held_qty(trades) == 15


def test_buy_after_partial_sell_uses_moving_average():
    trades = [buy(1, 1000, 10), sell(2, 1500, 5), buy(3, 2000, 5)]
    naive_all_buys = (10 * 1000 + 5 * 2000) / 15
    assert avg_cost(trades) == 1500.0
    assert avg_cost(trades) != pytest.approx(naive_all_buys)


def test_same_day_sell_listed_before_buy_is_processed_after_it():
    trades = [sell(1, 1200, 5), buy(1, 1000, 10)]
    assert held_qty(trades) == 5
    assert avg_cost(trades) == 1000.0


def test_avg_cost_none_when_flat():
    assert avg_cost([buy(1, 1000, 10), sell(2, 1100, 10)]) is None
    assert avg_cost([]) is None


def test_return_pct_value():
    assert return_pct(1650, 1500.0) == pytest.approx(10.0)
    assert return_pct(1350, 1500.0) == pytest.approx(-10.0)


def test_return_pct_none_when_price_or_avg_missing():
    assert return_pct(None, 1500.0) is None
    assert return_pct(1650, None) is None


def test_realized_return_pct_across_several_trades():
    trades = [buy(1, 1000, 10), buy(2, 2000, 10), sell(3, 1500, 12), sell(4, 2100, 8)]
    # in: 10000 + 20000 = 30000, out: 18000 + 16800 = 34800
    assert realized_return_pct(trades) == pytest.approx(16.0)


def test_holding_days_from_first_buy_to_last_sell():
    trades = [buy(1, 1000, 10), sell(31, 1100, 4), sell(31, 1100, 6)]
    assert holding_days(trades) == 30


def test_followed_rule_target_hit_requires_price_at_or_above_target():
    rule = SellRuleRow(target_price=2000, stop_price=None, notify_on_weaken=True)
    assert followed_rule("target_hit", 2000, rule) is True
    assert followed_rule("target_hit", 1999, rule) is False


def test_followed_rule_stop_requires_price_at_or_below_stop():
    rule = SellRuleRow(target_price=None, stop_price=900, notify_on_weaken=True)
    assert followed_rule("stop", 900, rule) is True
    assert followed_rule("stop", 901, rule) is False


def test_followed_rule_reason_weak_depends_on_notify_setting():
    on = SellRuleRow(target_price=None, stop_price=None, notify_on_weaken=True)
    off = SellRuleRow(target_price=None, stop_price=None, notify_on_weaken=False)
    assert followed_rule("reason_weak", 1000, on) is True
    assert followed_rule("reason_weak", 1000, off) is False


def test_followed_rule_need_cash_and_other_are_never_following_a_rule():
    rule = SellRuleRow(target_price=1, stop_price=10**9, notify_on_weaken=True)
    assert followed_rule("need_cash", 500, rule) is False
    assert followed_rule("other", 500, rule) is False


def test_followed_rule_without_a_rule_is_false():
    assert followed_rule("target_hit", 5000, None) is False
    assert followed_rule("stop", 1, None) is False
    assert followed_rule("reason_weak", 1, None) is False


def test_summarize_reviews_multi_type_counts_each_type():
    rows = [
        ReviewRow(["earnings", "theme"], return_pct=10.0, holding_days=20, followed_rule=True),
        ReviewRow(types=["theme"], return_pct=-10.0, holding_days=40, followed_rule=False),
    ]
    stats = {s.type: s for s in summarize_reviews(rows)}
    assert stats["theme"].count == 2
    assert stats["theme"].avg_return_pct == pytest.approx(0.0)
    assert stats["theme"].avg_holding_days == pytest.approx(30.0)
    assert stats["earnings"].count == 1
    assert stats["earnings"].avg_return_pct == pytest.approx(10.0)
    assert [s.type for s in summarize_reviews(rows)] == ["theme", "earnings"]


def test_followed_rate_is_a_fraction_and_none_when_empty():
    rows = [
        ReviewRow(["other"], 1.0, 1, True),
        ReviewRow(["other"], 1.0, 1, True),
        ReviewRow(["other"], 1.0, 1, False),
    ]
    assert followed_rate(rows) == pytest.approx(2 / 3)
    assert followed_rate([]) is None


def test_min_running_held_detects_a_dip_below_zero():
    trades = [buy(1, 1000, 10), sell(2, 1500, 15), buy(3, 2000, 10)]
    assert min_running_held(trades) == -5


def test_min_running_held_of_a_valid_history_is_never_negative():
    assert min_running_held([buy(1, 1000, 10), sell(2, 1500, 4)]) == 6
    assert min_running_held([]) == 0
