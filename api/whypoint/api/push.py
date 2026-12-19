from fastapi import APIRouter, Depends, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from whypoint.api.deps import CurrentUser, get_current_user, get_session
from whypoint.demo.users import track_anonymous
from whypoint.models import PushSubscription
from whypoint.schemas import PushSubscriptionIn, PushUnsubscribeIn

router = APIRouter(prefix="/push", tags=["push"], dependencies=[Depends(track_anonymous)])


@router.post("/subscriptions", status_code=204)
def subscribe(
    body: PushSubscriptionIn,
    user: CurrentUser = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    row = session.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if row is None:
        row = PushSubscription(endpoint=body.endpoint)
        session.add(row)
    row.user_id = user.id
    row.p256dh = body.keys.p256dh
    row.auth = body.keys.auth
    session.commit()
    return Response(status_code=204)


@router.delete("/subscriptions", status_code=204)
def unsubscribe(
    body: PushUnsubscribeIn,
    user: CurrentUser = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    session.execute(
        delete(PushSubscription).where(
            PushSubscription.endpoint == body.endpoint, PushSubscription.user_id == user.id
        )
    )
    session.commit()
    return Response(status_code=204)
