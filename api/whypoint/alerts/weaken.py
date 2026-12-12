import logging
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from whypoint.disclosures.rules import important_label
from whypoint.judge.verify import is_candidate
from whypoint.models import Alert, Judgment, NewsItem, Position, ReasonCard
from whypoint.reasons.service import latest_reason

logger = logging.getLogger(__name__)

WEAKEN_KIND = "reason_weaken"


def parse_since(raw: str | None) -> datetime | None:
    if raw is None or not raw.strip():
        return None
    try:
        since = datetime.fromisoformat(raw.strip())
    except ValueError:
        since = None
    if since is None or since.tzinfo is None:
        logger.warning("WEAKEN_ALERTS_SINCE invalid, weaken alerts off")
        return None
    return since.astimezone(UTC)


def create_weaken_alerts(session: Session, since: datetime) -> int:
    """Turn candidate judgments into reason_weaken alerts (or upgrade disclosure alerts)."""
    judgments = session.scalars(select(Judgment).where(Judgment.created_at >= since)).all()
    count = 0
    for j in judgments:
        if not is_candidate(j.label, j.confidence, j.quote_verified):
            continue
        if session.scalar(select(Alert.id).where(Alert.judgment_id == j.id)):
            continue
        card = session.get(ReasonCard, j.reason_card_id)
        position = card.position if card else None
        if position is None or position.status != "open":
            continue
        latest = latest_reason(session, position.id)
        if latest is None or latest.id != card.id:
            continue
        if position.sell_rule is not None and not position.sell_rule.notify_on_weaken:
            continue

        news = session.get(NewsItem, j.news_item_id)
        rcept_no = news.content_hash.removeprefix("dart:")
        existing = session.scalars(
            select(Alert).where(
                Alert.position_id == position.id,
                Alert.basis == rcept_no,
                Alert.kind.in_(("disclosure", WEAKEN_KIND)),
            )
        ).all()
        if any(a.kind == WEAKEN_KIND for a in existing):
            continue
        extra = {"quote": j.quote, "reason_card_id": j.reason_card_id}
        if existing:
            alert = existing[0]
            alert.payload = {**alert.payload, **extra}
            alert.kind = WEAKEN_KIND
            alert.judgment_id = j.id
            alert.read_at = None
            alert.pushed_at = None
            alert.created_at = datetime.now(UTC)
        else:
            payload = {
                "title": news.title,
                "url": news.url,
                "label": important_label(news.title),
                **extra,
            }
            session.add(
                Alert(
                    user_id=position.user_id,
                    position_id=position.id,
                    kind=WEAKEN_KIND,
                    basis=rcept_no,
                    trade_date=news.published_at,
                    judgment_id=j.id,
                    payload=payload,
                )
            )
        session.flush()
        count += 1
    return count


def needs_review(position: Position) -> bool:
    if position.status != "open" or not position.reason_cards:
        return False
    latest = position.reason_cards[-1]
    return any(
        a.kind == WEAKEN_KIND
        and a.user_action is None
        and a.payload.get("reason_card_id") == latest.id
        for a in position.alerts
    )


def record_weaken_response(session: Session, position_id: str, action: str) -> int:
    result = session.execute(
        update(Alert)
        .where(
            Alert.position_id == position_id,
            Alert.kind == WEAKEN_KIND,
            Alert.user_action.is_(None),
        )
        .values(user_action=action, read_at=func.coalesce(Alert.read_at, datetime.now(UTC)))
    )
    return result.rowcount
