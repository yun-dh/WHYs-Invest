from sqlalchemy import select
from sqlalchemy.orm import Session

from whypoint.constants import CHART_PRESETS, REASON_TYPES
from whypoint.holdings.service import InvalidTrade, get_owned_position
from whypoint.models import Position, ReasonCard, SellRule


def record_weaken_response(session: Session, position_id: str, action: str) -> int:
    # Local import: alerts.weaken imports this module (latest_reason).
    from whypoint.alerts.weaken import record_weaken_response as record

    return record(session, position_id, action)


def _require_open(position: Position) -> None:
    if position.status != "open":
        raise InvalidTrade("a closed position can no longer be changed")


def add_reason_version(
    session: Session,
    user_id: str,
    position_id: str,
    types: list[str],
    memo: str | None,
    source_title: str | None,
) -> ReasonCard:
    position = get_owned_position(session, user_id, position_id)
    _require_open(position)
    if not types or any(t not in REASON_TYPES for t in types):
        raise InvalidTrade("choose at least one valid reason type")

    version = max((c.version for c in position.reason_cards), default=0) + 1
    card = ReasonCard(
        version=version,
        types=list(types),
        memo=memo,
        source_title=source_title,
        keywords=[],
        status="keep",
    )
    position.reason_cards.append(card)
    record_weaken_response(session, position.id, "edit_reason")
    session.commit()
    return card


def latest_reason(session: Session, position_id: str) -> ReasonCard | None:
    return session.scalars(
        select(ReasonCard)
        .where(ReasonCard.position_id == position_id)
        .order_by(ReasonCard.version.desc())
    ).first()


def set_sell_rule(
    session: Session,
    user_id: str,
    position_id: str,
    target_price: int | None,
    stop_price: int | None,
    chart_preset: str | None,
    chart_param: int | None,
    notify_on_weaken: bool,
) -> SellRule:
    position = get_owned_position(session, user_id, position_id)
    _require_open(position)
    for price in (target_price, stop_price):
        if price is not None and price <= 0:
            raise InvalidTrade("prices must be positive")
    if chart_preset is not None and chart_preset not in CHART_PRESETS:
        raise InvalidTrade("unknown chart preset")
    if chart_preset == "drop_pct":
        if chart_param is None or chart_param <= 0:
            raise InvalidTrade("drop_pct needs a positive percentage")
    else:
        chart_param = None

    rule = position.sell_rule or SellRule()
    rule.target_price = target_price
    rule.stop_price = stop_price
    rule.chart_preset = chart_preset
    rule.chart_param = chart_param
    rule.notify_on_weaken = notify_on_weaken
    position.sell_rule = rule
    record_weaken_response(session, position.id, "edit_rule")
    session.commit()
    return rule
