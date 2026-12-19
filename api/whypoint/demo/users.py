from fastapi import Depends
from sqlalchemy import ColumnElement, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from whypoint.core.auth import CurrentUser, get_current_user
from whypoint.core.db import get_session
from whypoint.models import DemoUser, Position


def ensure_demo_user(session: Session, user_id: str) -> DemoUser:
    demo = session.get(DemoUser, user_id)
    if demo is None:
        try:
            with session.begin_nested():  # savepoint: a lost race must not undo the caller's work
                demo = DemoUser(user_id=user_id)
                session.add(demo)
        except IntegrityError:  # another request inserted it first
            demo = session.get(DemoUser, user_id)
    return demo


def not_demo_position() -> ColumnElement[bool]:
    return Position.user_id.not_in(select(DemoUser.user_id))


def track_anonymous(
    user: CurrentUser = Depends(get_current_user), session: Session = Depends(get_session)
) -> None:
    """Mark anonymous users on every request so their positions never reach the pipeline."""
    if user.is_anonymous:
        ensure_demo_user(session, user.id)
        session.commit()
