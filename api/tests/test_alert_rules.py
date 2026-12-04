from datetime import date, timedelta

from whypoint.alerts.rules import RuleSpec, Trigger, evaluate
from whypoint.sources.prices import Bar

D0 = date(2026, 11, 1)
OPEN = date(2026, 1, 1)


def bars(*closes, lows=None, highs=None):
    out = []
    for i, c in enumerate(closes):
        lo = lows[i] if lows else c
        hi = highs[i] if highs else c
        out.append(Bar(D0 + timedelta(days=i), c, hi, lo, c))
    return out


def rule(**kw):
    base = {"target_price": None, "stop_price": None, "chart_preset": None, "chart_param": None}
    return RuleSpec(**{**base, **kw})


def last(b):
    return b[-1].trade_date


def test_stop_close_basis():
    b = bars(100, 95)
    assert evaluate(b, rule(stop_price=96), 100.0, OPEN, last(b)) == [
        Trigger("price_stop", "close", last(b), 96, 95, 95, None)
    ]


def test_stop_touch_basis_when_close_recovers():
    b = bars(100, 98, lows=[99, 94])
    assert evaluate(b, rule(stop_price=96), 100.0, OPEN, last(b)) == [
        Trigger("price_stop", "touch", last(b), 96, 94, 98, None)
    ]


def test_stop_equal_to_close_counts():
    b = bars(100, 96)
    assert evaluate(b, rule(stop_price=96), 100.0, OPEN, last(b))[0].basis == "close"


def test_stop_not_repeated_while_condition_holds():
    b = bars(100, 95, 94)
    assert evaluate(b, rule(stop_price=96), 100.0, OPEN, last(b)) == []


def test_stop_realerts_after_a_day_above():
    b = bars(95, 100, 95)
    assert len(evaluate(b, rule(stop_price=96), 100.0, OPEN, last(b))) == 1


def test_target_close_and_touch():
    b = bars(100, 110)
    assert evaluate(b, rule(target_price=110), 100.0, OPEN, last(b))[0].basis == "close"
    b = bars(100, 105, highs=[100, 112])
    t = evaluate(b, rule(target_price=110), 100.0, OPEN, last(b))[0]
    assert (t.kind, t.basis, t.observed, t.close) == ("price_target", "touch", 112, 105)


def test_ma20_cross_down():
    # 21 bars. MA20 at D = (19*100 + 90) / 20 = 99.5; at D-1 the close 100 is not below MA 100.
    b = bars(*([100] * 20), 90)
    assert evaluate(b, rule(chart_preset="below_ma20"), 100.0, OPEN, last(b)) == [
        Trigger("chart", "close", last(b), round(99.5), 90, 90, "below_ma20")
    ]


def test_ma_skipped_when_history_too_short():
    b = bars(*([100] * 19), 90)  # 20 bars < n+1
    assert evaluate(b, rule(chart_preset="below_ma20"), 100.0, OPEN, last(b)) == []


def test_drop_pct():
    b = bars(95, 89)
    t = evaluate(b, rule(chart_preset="drop_pct", chart_param=10), 100.0, OPEN, last(b))
    assert t == [Trigger("chart", "close", last(b), 90, 89, 89, "drop_pct")]


def test_drop_pct_skipped_without_avg_cost():
    b = bars(95, 89)
    assert evaluate(b, rule(chart_preset="drop_pct", chart_param=10), None, OPEN, last(b)) == []


def test_previous_day_before_opening_counts_as_not_met():
    b = bars(95, 94)
    assert len(evaluate(b, rule(stop_price=96), 100.0, last(b), last(b))) == 1


def test_bar_before_opening_gives_nothing():
    # Held from the day after the last bar: that bar's prices are not this position's.
    b = bars(85, 85)
    opened = last(b) + timedelta(days=3)
    assert evaluate(b, rule(stop_price=90), 100.0, opened, last(b)) == []


def test_missing_as_of_bar_gives_nothing():
    b = bars(100, 95)
    assert evaluate(b, rule(stop_price=96), 100.0, OPEN, last(b) + timedelta(days=1)) == []


def test_no_rule_gives_nothing():
    b = bars(100, 50)
    assert evaluate(b, rule(), 100.0, OPEN, last(b)) == []
