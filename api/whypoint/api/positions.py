from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from whypoint.api.deps import CurrentUser, get_current_user, get_session
from whypoint.holdings.calc import avg_cost, held_qty
from whypoint.holdings.service import (
    delete_position,
    get_owned_position,
    record_buy,
    record_sell,
    trade_rows,
)
from whypoint.models import Position
from whypoint.reasons.service import add_reason_version, set_sell_rule
from whypoint.schemas import (
    BuyIn,
    PositionDetail,
    ReasonIn,
    ReasonOut,
    SellIn,
    SellRuleIn,
    SellRuleOut,
    TradeOut,
)

router = APIRouter(prefix="/positions", tags=["positions"])


def to_detail(position: Position) -> PositionDetail:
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
        reason=ReasonOut.model_validate(latest) if latest else None,
        reason_versions=latest.version if latest else 0,
        sell_rule=SellRuleOut.model_validate(position.sell_rule) if position.sell_rule else None,
        trades=[TradeOut.model_validate(t) for t in position.trades],
    )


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
    if body.sell_rule is not None:
        set_sell_rule(session, user.id, position.id, **body.sell_rule.model_dump())
    session.refresh(position)
    return to_detail(position)


@router.get("/{position_id}", response_model=PositionDetail)
def get_position(
    position_id: str,
    user: CurrentUser = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> PositionDetail:
    return to_detail(get_owned_position(session, user.id, position_id))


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
