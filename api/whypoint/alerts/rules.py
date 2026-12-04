"""Pure price and chart alert rules. No database, no I/O."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from whypoint.sources.prices import Bar

_MA_PERIODS = {"below_ma20": 20, "below_ma60": 60}


@dataclass(frozen=True)
class RuleSpec:
    target_price: int | None
    stop_price: int | None
    chart_preset: str | None
    chart_param: int | None


@dataclass(frozen=True)
class Trigger:
    kind: str  # 'price_target' | 'price_stop' | 'chart'
    basis: str  # 'close' | 'touch'
    trade_date: date
    threshold: int  # the level that was crossed
    observed: int  # the value that crossed it: close, or the day's high/low for 'touch'
    close: int
    preset: str | None


@dataclass(frozen=True)
class _Hit:
    basis: str
    threshold: int
    observed: int


# A check looks at bar i of the ordered history and says whether the condition holds there.
_Check = Callable[[list[Bar], int], _Hit | None]


def _target(level: int) -> _Check:
    def check(bars: list[Bar], i: int) -> _Hit | None:
        bar = bars[i]
        if bar.close >= level:
            return _Hit("close", level, bar.close)
        if bar.high >= level:
            return _Hit("touch", level, bar.high)
        return None

    return check


def _stop(level: int) -> _Check:
    def check(bars: list[Bar], i: int) -> _Hit | None:
        bar = bars[i]
        if bar.close <= level:
            return _Hit("close", level, bar.close)
        if bar.low <= level:
            return _Hit("touch", level, bar.low)
        return None

    return check


def _below_ma(period: int) -> _Check:
    def check(bars: list[Bar], i: int) -> _Hit | None:
        window = bars[i - period + 1 : i + 1]
        ma = sum(b.close for b in window) / period
        if bars[i].close < ma:
            return _Hit("close", round(ma), bars[i].close)
        return None

    return check


def _drop_pct(avg_cost: float, pct: int) -> _Check:
    level = avg_cost * (1 - pct / 100)

    def check(bars: list[Bar], i: int) -> _Hit | None:
        if bars[i].close <= level:
            return _Hit("close", round(level), bars[i].close)
        return None

    return check


_Named = tuple[str, str | None, _Check]  # (kind, preset, check)


def _checks(rule: RuleSpec, avg_cost: float | None, idx: int) -> list[_Named]:
    checks: list[_Named] = []
    if rule.target_price is not None:
        checks.append(("price_target", None, _target(rule.target_price)))
    if rule.stop_price is not None:
        checks.append(("price_stop", None, _stop(rule.stop_price)))
    preset = rule.chart_preset
    if preset in _MA_PERIODS:
        period = _MA_PERIODS[preset]
        # Both D and D-1 need a full window to tell "newly met", so n+1 bars up to D.
        if idx >= period:
            checks.append(("chart", preset, _below_ma(period)))
    elif preset == "drop_pct" and avg_cost is not None and rule.chart_param is not None:
        checks.append(("chart", preset, _drop_pct(avg_cost, rule.chart_param)))
    return checks


def evaluate(
    bars: list[Bar], rule: RuleSpec, avg_cost: float | None, opened_at: date, as_of: date
) -> list[Trigger]:
    """Conditions newly met on `as_of`: met that day and not met on the previous bar.

    A previous bar dated before the position was opened counts as not met, and a day before the
    position was opened is never judged (those prices were not this position's).
    """
    if as_of < opened_at:
        return []
    ordered = sorted(bars, key=lambda b: b.trade_date)
    idx = next((i for i, b in enumerate(ordered) if b.trade_date == as_of), None)
    if idx is None:
        return []

    triggers = []
    for kind, preset, check in _checks(rule, avg_cost, idx):
        hit = check(ordered, idx)
        if hit is None:
            continue
        prev_met = (
            idx > 0
            and ordered[idx - 1].trade_date >= opened_at
            and check(ordered, idx - 1) is not None
        )
        if not prev_met:
            close = ordered[idx].close
            triggers.append(
                Trigger(kind, hit.basis, as_of, hit.threshold, hit.observed, close, preset)
            )
    return triggers
