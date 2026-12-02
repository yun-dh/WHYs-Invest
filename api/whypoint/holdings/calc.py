"""Pure holdings arithmetic. No database, no I/O."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class TradeRow:
    side: str  # 'buy' | 'sell'
    traded_at: date
    price: int
    qty: int


@dataclass(frozen=True)
class SellRuleRow:
    target_price: int | None
    stop_price: int | None
    notify_on_weaken: bool


@dataclass(frozen=True)
class ReviewRow:
    types: list[str]
    return_pct: float
    holding_days: int
    followed_rule: bool


@dataclass(frozen=True)
class ReasonTypeStat:
    type: str
    count: int
    avg_return_pct: float
    avg_holding_days: float


def _chronological(trades: list[TradeRow]) -> list[TradeRow]:
    # Same-day buys are applied before same-day sells.
    return sorted(trades, key=lambda t: (t.traded_at, t.side == "sell"))


def held_qty(trades: list[TradeRow]) -> int:
    return sum(t.qty if t.side == "buy" else -t.qty for t in trades)


def min_running_held(trades: list[TradeRow]) -> int:
    """Lowest quantity held right after any trade, replayed in date order (0 if no trades)."""
    held = 0
    lowest: int | None = None
    for t in _chronological(trades):
        held += t.qty if t.side == "buy" else -t.qty
        lowest = held if lowest is None else min(lowest, held)
    return lowest if lowest is not None else 0


def avg_cost(trades: list[TradeRow]) -> float | None:
    """Moving-average cost: sells reduce quantity but never change the average."""
    held = 0
    avg = 0.0
    for t in _chronological(trades):
        if t.side == "buy":
            avg = (held * avg + t.price * t.qty) / (held + t.qty)
            held += t.qty
        else:
            held -= t.qty
    return avg if held > 0 else None


def return_pct(price: int | None, avg: float | None) -> float | None:
    if price is None or avg is None:
        return None
    return (price - avg) / avg * 100


def realized_return_pct(trades: list[TradeRow]) -> float:
    cost = sum(t.price * t.qty for t in trades if t.side == "buy")
    proceeds = sum(t.price * t.qty for t in trades if t.side == "sell")
    return (proceeds - cost) / cost * 100


def holding_days(trades: list[TradeRow]) -> int:
    first_buy = min(t.traded_at for t in trades if t.side == "buy")
    sells = [t.traded_at for t in trades if t.side == "sell"]
    end = max(sells) if sells else max(t.traded_at for t in trades)
    return (end - first_buy).days


def followed_rule(sell_reason: str, price: int, rule: SellRuleRow | None) -> bool:
    if rule is None:
        return False
    if sell_reason == "target_hit":
        return rule.target_price is not None and price >= rule.target_price
    if sell_reason == "stop":
        return rule.stop_price is not None and price <= rule.stop_price
    if sell_reason == "reason_weak":
        return rule.notify_on_weaken
    return False


def summarize_reviews(rows: list[ReviewRow]) -> list[ReasonTypeStat]:
    by_type: dict[str, list[ReviewRow]] = defaultdict(list)
    for row in rows:
        for type_ in row.types:
            by_type[type_].append(row)
    stats = [
        ReasonTypeStat(
            type=type_,
            count=len(group),
            avg_return_pct=sum(r.return_pct for r in group) / len(group),
            avg_holding_days=sum(r.holding_days for r in group) / len(group),
        )
        for type_, group in by_type.items()
    ]
    return sorted(stats, key=lambda s: (-s.count, s.type))


def followed_rate(rows: list[ReviewRow]) -> float | None:
    """Fraction (0..1) of reviewed sales that followed the rule set at purchase."""
    if not rows:
        return None
    return sum(r.followed_rule for r in rows) / len(rows)
