import json
import logging
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from whypoint.models import Alert, Position, PushSubscription

logger = logging.getLogger(__name__)

PUSH_KINDS: tuple[str, ...] = ("reason_weaken", "price_target", "price_stop", "chart")
_PRIORITY = {"reason_weaken": 0, "price_stop": 1, "price_target": 1, "chart": 2}
_BODY = {
    "reason_weaken": "산 이유를 약하게 할 수 있는 공시가 있어요",
    "price_target": "정해 둔 목표가·손절가에 닿았어요",
    "price_stop": "정해 둔 목표가·손절가에 닿았어요",
    "chart": "정해 둔 차트 조건에 닿았어요 (종가 기준)",
}


class PushGone(Exception):
    """The push service says the subscription is expired (404/410)."""


Sender = Callable[[PushSubscription, dict], None]


@dataclass
class PushStats:
    sent: int = 0
    gone: int = 0
    failed: int = 0


def push_payload(kind: str, stock_name: str) -> dict:
    return {"title": stock_name, "body": _BODY[kind], "url": "/alerts"}


def send_pending_pushes(session: Session, sender: Sender) -> PushStats:
    """Send one push per position for unpushed alerts and stamp them. Does not commit."""
    stats = PushStats()
    alerts = session.scalars(
        select(Alert)
        .join(Position, Position.id == Alert.position_id)
        .where(Alert.pushed_at.is_(None), Alert.kind.in_(PUSH_KINDS))
        .order_by(Alert.created_at)
    ).all()
    groups: dict[str, list[Alert]] = defaultdict(list)
    for a in alerts:
        groups[a.position_id].append(a)

    now = datetime.now(UTC)
    for group in groups.values():
        for a in group:
            a.pushed_at = now
        position = group[0].position
        live = [a for a in group if a.read_at is None]
        if position.status != "open" or not live:
            continue
        top = min(live, key=lambda a: _PRIORITY[a.kind])
        payload = push_payload(top.kind, position.stock.name)
        subs = session.scalars(
            select(PushSubscription).where(PushSubscription.user_id == top.user_id)
        ).all()
        delivered = False
        for sub in subs:
            try:
                sender(sub, payload)
                delivered = True
            except PushGone:
                session.delete(sub)
                stats.gone += 1
            except Exception as e:  # noqa: BLE001 - never log the message: it may hold the endpoint
                logger.warning("push send failed: %s", type(e).__name__)
                stats.failed += 1
        stats.sent += delivered
    return stats


def make_webpush_sender(private_key: str, subject: str) -> Sender:
    from pywebpush import WebPushException, webpush

    def send(sub: PushSubscription, payload: dict) -> None:
        try:
            webpush(
                subscription_info={
                    "endpoint": sub.endpoint,
                    "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
                },
                data=json.dumps(payload),
                vapid_private_key=private_key,
                vapid_claims={"sub": subject},
                ttl=43200,  # default 0 lets push services drop it while the phone sleeps
                timeout=10,  # default None can hang the job
            )
        except WebPushException as e:
            status = getattr(e.response, "status_code", None)
            if status in (404, 410):
                raise PushGone() from None
            logger.warning("push service status: %s", status)  # never the endpoint or message
            raise

    return send
