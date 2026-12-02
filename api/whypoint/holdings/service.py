from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from whypoint.constants import SELL_REASONS
from whypoint.holdings.calc import (
    SellRuleRow,
    TradeRow,
    followed_rule,
    held_qty,
    holding_days,
    min_running_held,
    realized_return_pct,
)
from whypoint.models import Position, SellReview, Stock, Trade


class DomainError(Exception):
    pass


class NotFound(DomainError):
    pass


class InvalidTrade(DomainError):
    pass


def trade_rows(position: Position) -> list[TradeRow]:
    return [TradeRow(t.side, t.traded_at, t.price, t.qty) for t in position.trades]


def get_owned_position(session: Session, user_id: str, position_id: str) -> Position:
    position = session.scalars(
        select(Position).where(Position.id == position_id, Position.user_id == user_id)
    ).first()
    if position is None:
        raise NotFound("position not found")
    return position


def _require_positive(price: int, qty: int) -> None:
    if price <= 0 or qty <= 0:
        raise InvalidTrade("price and quantity must be positive")


def record_buy(
    session: Session, user_id: str, stock_code: str, traded_at: date, price: int, qty: int
) -> Position:
    _require_positive(price, qty)
    if session.get(Stock, stock_code) is None:
        raise NotFound("stock not found")

    position = session.scalars(
        select(Position).where(
            Position.user_id == user_id,
            Position.stock_code == stock_code,
            Position.status == "open",
        )
    ).first()
    if position is None:
        position = Position(
            user_id=user_id, stock_code=stock_code, status="open", opened_at=traded_at
        )
        session.add(position)
    else:
        position.opened_at = min(position.opened_at, traded_at)

    position.trades.append(Trade(side="buy", traded_at=traded_at, price=price, qty=qty))
    session.commit()
    return position


def record_sell(
    session: Session,
    user_id: str,
    position_id: str,
    traded_at: date,
    price: int,
    qty: int,
    sell_reason: str,
) -> Position:
    position = get_owned_position(session, user_id, position_id)
    _require_positive(price, qty)
    if sell_reason not in SELL_REASONS:
        raise InvalidTrade("unknown sell reason")

    rows = trade_rows(position)
    if traded_at < min(t.traded_at for t in rows if t.side == "buy"):
        raise InvalidTrade("sale date is before the first purchase")
    # Replay in date order: a back-dated sale must not exceed what was held on that date,
    # otherwise the moving-average cost goes meaningless.
    if min_running_held([*rows, TradeRow("sell", traded_at, price, qty)]) < 0:
        raise InvalidTrade("cannot sell more than was held on that date")

    position.trades.append(Trade(side="sell", traded_at=traded_at, price=price, qty=qty))
    rows = trade_rows(position)

    if held_qty(rows) == 0:
        rule = position.sell_rule
        rule_row = (
            SellRuleRow(rule.target_price, rule.stop_price, rule.notify_on_weaken)
            if rule is not None
            else None
        )
        position.status = "closed"
        position.closed_at = traded_at
        position.sell_review = SellReview(
            sell_reason=sell_reason,
            followed_rule=followed_rule(sell_reason, price, rule_row),
            return_pct=realized_return_pct(rows),
            holding_days=holding_days(rows),
        )

    session.commit()
    return position


def delete_position(session: Session, user_id: str, position_id: str) -> None:
    position = get_owned_position(session, user_id, position_id)
    session.delete(position)
    session.commit()


def undo_last_trade(session: Session, user_id: str, position_id: str) -> Position | None:
    """Remove the chronologically last trade. Returns None when that deleted the position."""
    position = get_owned_position(session, user_id, position_id)
    ordered = sorted(position.trades, key=lambda t: (t.traded_at, t.side == "sell"))

    if len(ordered) == 1:
        session.delete(position)
        session.commit()
        return None

    last = ordered[-1]
    remaining = [t for t in ordered if t is not last]
    if sum(t.qty if t.side == "buy" else -t.qty for t in remaining) == 0:
        raise InvalidTrade("undoing this would leave nothing held; delete the position instead")

    position.trades.remove(last)
    position.opened_at = min(t.traded_at for t in remaining if t.side == "buy")
    if position.status == "closed":
        position.status = "open"
        position.closed_at = None
        position.sell_review = None
    session.commit()
    return position
