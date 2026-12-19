import logging
from typing import Literal

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from whypoint.alerts.weaken import needs_review
from whypoint.api.deps import (
    CurrentUser,
    PriceSource,
    get_current_user,
    get_price_source,
    get_session,
)
from whypoint.demo.users import track_anonymous
from whypoint.holdings.calc import avg_cost, held_qty, return_pct
from whypoint.holdings.service import (
    delete_position,
    get_owned_position,
    record_buy,
    record_sell,
    trade_rows,
    undo_last_trade,
)
from whypoint.models import Alert, Position
from whypoint.reasons.service import add_reason_version, set_sell_rule
from whypoint.schemas import (
    BuyIn,
    PositionDetail,
    PositionListItem,
    ReasonIn,
    ReasonOut,
    SellIn,
    SellRuleIn,
    SellRuleOut,
    TradeOut,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/positions", tags=["positions"], dependencies=[Depends(track_anonymous)])


def safe_prices(source: PriceSource, codes: list[str]) -> dict[str, int]:
    """A broken price source must never take the holdings screens down."""
    if not codes:
        return {}
    try:
        return source.latest_close(codes)
    except Exception:
        logger.exception("price source failed")
        return {}


def to_detail(position: Position, current_price: int | None = None) -> PositionDetail:
    rows = trade_rows(position)
    latest = position.reason_cards[-1] if position.reason_cards else None
    return PositionDetail(
        id=position.id,
        stock_code=position.stock_code,
        stock_name=position.stock.name,
        status=position.status,
        opened_at=position.opened_at,
        closed_at=position.closed_at,
        held_qty=held_qty(rows),
        avg_cost=avg_cost(rows),
        reason=(
            ReasonOut.model_validate(latest).model_copy(
                update={"status": "review" if needs_review(position) else "keep"}
            )
            if latest
            else None
        ),
        reason_versions=latest.version if latest else 0,
        sell_rule=SellRuleOut.model_validate(position.sell_rule) if position.sell_rule else None,
        trades=[TradeOut.model_validate(t) for t in position.trades],
        current_price=current_price,
        return_pct=return_pct(current_price, avg_cost(rows)),
    )


@router.get("", response_model=list[PositionListItem])
def list_positions(
    status: Literal["open", "closed"] = "open",
    user: CurrentUser = Depends(get_current_user),
    session: Session = Depends(get_session),
    prices: PriceSource = Depends(get_price_source),
) -> list[PositionListItem]:
    positions = session.scalars(
        select(Position)
        .where(Position.user_id == user.id, Position.status == status)
        .order_by(Position.opened_at.desc(), Position.id)
    ).all()
    closes = (
        safe_prices(prices, sorted({p.stock_code for p in positions})) if status == "open" else {}
    )

    unread = dict(
        session.execute(
            select(Alert.position_id, func.count())
            .where(
                Alert.user_id == user.id,
                Alert.read_at.is_(None),
                Alert.position_id.in_([p.id for p in positions]),
            )
            .group_by(Alert.position_id)
        ).all()
    )

    items = []
    for position in positions:
        rows = trade_rows(position)
        avg = avg_cost(rows)
        price = closes.get(position.stock_code)
        latest = position.reason_cards[-1] if position.reason_cards else None
        items.append(
            PositionListItem(
                id=position.id,
                stock_code=position.stock_code,
                stock_name=position.stock.name,
                status=position.status,
                held_qty=held_qty(rows),
                avg_cost=avg,
                current_price=price,
                return_pct=return_pct(price, avg),
                reason_types=latest.types if latest else [],
                reason_memo=latest.memo if latest else None,
                reason_status=("review" if needs_review(position) else "keep") if latest else None,
                has_sell_rule=position.sell_rule is not None,
                unread_alerts=unread.get(position.id, 0),
            )
        )
    return items


@router.post("/buy", status_code=201, response_model=PositionDetail)
def buy(
    body: BuyIn,
    user: CurrentUser = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> PositionDetail:
    position = record_buy(session, user.id, body.stock_code, body.traded_at, body.price, body.qty)
    if body.reason is not None:
        add_reason_version(
            session,
            user.id,
            position.id,
            body.reason.types,
            body.reason.memo,
            body.reason.source_title,
        )
    # A rule set earlier must not be wiped by a later purchase of the same stock.
    if body.sell_rule is not None and position.sell_rule is None:
        set_sell_rule(session, user.id, position.id, **body.sell_rule.model_dump())
    session.refresh(position)
    return to_detail(position)


@router.get("/{position_id}", response_model=PositionDetail)
def get_position(
    position_id: str,
    user: CurrentUser = Depends(get_current_user),
    session: Session = Depends(get_session),
    prices: PriceSource = Depends(get_price_source),
) -> PositionDetail:
    position = get_owned_position(session, user.id, position_id)
    price = None
    if position.status == "open":
        price = safe_prices(prices, [position.stock_code]).get(position.stock_code)
    return to_detail(position, price)


@router.put("/{position_id}/reason", response_model=PositionDetail)
def put_reason(
    position_id: str,
    body: ReasonIn,
    user: CurrentUser = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> PositionDetail:
    add_reason_version(session, user.id, position_id, body.types, body.memo, body.source_title)
    return to_detail(get_owned_position(session, user.id, position_id))


@router.put("/{position_id}/sell-rule", response_model=PositionDetail)
def put_sell_rule(
    position_id: str,
    body: SellRuleIn,
    user: CurrentUser = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> PositionDetail:
    set_sell_rule(session, user.id, position_id, **body.model_dump())
    return to_detail(get_owned_position(session, user.id, position_id))


@router.post("/{position_id}/sell", response_model=PositionDetail)
def sell(
    position_id: str,
    body: SellIn,
    user: CurrentUser = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> PositionDetail:
    position = record_sell(
        session, user.id, position_id, body.traded_at, body.price, body.qty, body.sell_reason
    )
    return to_detail(position)


@router.delete("/{position_id}", status_code=204)
def remove(
    position_id: str,
    user: CurrentUser = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    delete_position(session, user.id, position_id)
    return Response(status_code=204)


@router.delete("/{position_id}/trades/last", response_model=None)
def undo_last(
    position_id: str,
    user: CurrentUser = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> PositionDetail | Response:
    position = undo_last_trade(session, user.id, position_id)
    if position is None:
        return Response(status_code=204)
    return to_detail(position)
