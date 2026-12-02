from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from whypoint.api.deps import CurrentUser, get_current_user, get_session
from whypoint.holdings.calc import ReviewRow, followed_rate, summarize_reviews
from whypoint.models import Position
from whypoint.schemas import ReasonTypeStatOut, ReviewSummary

router = APIRouter(prefix="/reviews", tags=["reviews"])

NO_REASON = "none"


@router.get("/summary", response_model=ReviewSummary)
def summary(
    user: CurrentUser = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ReviewSummary:
    positions = session.scalars(
        select(Position).where(Position.user_id == user.id, Position.status == "closed")
    ).all()

    rows = []
    for position in positions:
        review = position.sell_review
        if review is None:
            continue
        latest = position.reason_cards[-1] if position.reason_cards else None
        rows.append(
            ReviewRow(
                types=latest.types if latest and latest.types else [NO_REASON],
                return_pct=review.return_pct,
                holding_days=review.holding_days,
                followed_rule=review.followed_rule,
            )
        )

    return ReviewSummary(
        review_count=len(rows),
        followed_rate=followed_rate(rows),
        by_reason_type=[
            ReasonTypeStatOut(
                type=s.type,
                count=s.count,
                avg_return_pct=s.avg_return_pct,
                avg_holding_days=s.avg_holding_days,
            )
            for s in summarize_reviews(rows)
        ],
    )
