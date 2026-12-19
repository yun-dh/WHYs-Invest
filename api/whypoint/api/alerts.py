from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from whypoint.alerts.weaken import WEAKEN_KIND
from whypoint.api.deps import CurrentUser, get_current_user, get_session
from whypoint.demo.users import track_anonymous
from whypoint.holdings.service import NotFound
from whypoint.models import Alert
from whypoint.schemas import AlertActionIn, AlertOut, UnreadCountOut

router = APIRouter(prefix="/alerts", tags=["alerts"], dependencies=[Depends(track_anonymous)])

LIST_LIMIT = 100


def _out(alert: Alert) -> AlertOut:
    position = alert.position
    reason = position.reason_cards[-1] if position.reason_cards else None
    payload = alert.payload or {}
    return AlertOut(
        id=alert.id,
        position_id=position.id,
        stock_code=position.stock_code,
        stock_name=position.stock.name,
        kind=alert.kind,
        basis=alert.basis,
        trade_date=alert.trade_date,
        threshold=payload.get("threshold"),
        observed=payload.get("observed"),
        close=payload.get("close"),
        preset=payload.get("preset"),
        title=payload.get("title"),
        url=payload.get("url"),
        label=payload.get("label"),
        quote=payload.get("quote"),
        user_action=alert.user_action,
        position_open=position.status == "open",
        reason_types=reason.types if reason else [],
        reason_memo=reason.memo if reason else None,
        created_at=alert.created_at,
        read_at=alert.read_at,
    )


@router.get("", response_model=list[AlertOut])
def list_alerts(
    user: CurrentUser = Depends(get_current_user), session: Session = Depends(get_session)
) -> list[AlertOut]:
    alerts = session.scalars(
        select(Alert)
        .where(Alert.user_id == user.id)
        .order_by(Alert.created_at.desc(), Alert.trade_date.desc())
        .limit(LIST_LIMIT)
    ).all()
    return [_out(a) for a in alerts]


# Declared before "/{alert_id}/read" so the fixed path is never read as an id.
@router.get("/unread-count", response_model=UnreadCountOut)
def unread_count(
    user: CurrentUser = Depends(get_current_user), session: Session = Depends(get_session)
) -> UnreadCountOut:
    count = session.scalar(
        select(func.count())
        .select_from(Alert)
        .where(Alert.user_id == user.id, Alert.read_at.is_(None))
    )
    return UnreadCountOut(count=count or 0)


@router.post("/{alert_id}/read", status_code=204)
def mark_read(
    alert_id: str,
    user: CurrentUser = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    alert = session.get(Alert, alert_id)
    if alert is None or alert.user_id != user.id:
        raise NotFound("alert not found")
    if alert.read_at is None:
        alert.read_at = datetime.now(UTC)
        session.commit()
    return Response(status_code=204)


@router.post("/{alert_id}/action", status_code=204)
def respond(
    alert_id: str,
    body: AlertActionIn,
    user: CurrentUser = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    alert = session.get(Alert, alert_id)
    if alert is None or alert.user_id != user.id:
        raise NotFound("alert not found")
    if alert.kind != WEAKEN_KIND:
        raise HTTPException(status_code=400, detail="only reason_weaken alerts take a response")
    if alert.user_action is None:
        alert.user_action = body.action
        if alert.read_at is None:
            alert.read_at = datetime.now(UTC)
        session.commit()
    return Response(status_code=204)
