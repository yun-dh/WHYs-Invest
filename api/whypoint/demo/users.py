from datetime import datetime, timedelta

from fastapi import Depends
from sqlalchemy import ColumnElement, delete, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from whypoint.core.auth import CurrentUser, get_current_user
from whypoint.core.db import get_session
from whypoint.models import DemoUser, Position, PushSubscription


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


def split_cleanup_targets(ids: list[str], upgraded: set[str]) -> tuple[list[str], list[str]]:
    """(wipe with data, only unmark). A missing auth row counts as demo, not upgraded."""
    return [i for i in ids if i not in upgraded], [i for i in ids if i in upgraded]


def cleanup_demo_users(
    session: Session, now: datetime, max_age: timedelta = timedelta(hours=24)
) -> int:
    """Delete demo users older than max_age with all their data. Returns how many were removed."""
    ids = list(session.scalars(select(DemoUser.user_id).where(DemoUser.created_at < now - max_age)))
    if not ids:
        return 0
    is_pg = session.get_bind().dialect.name == "postgresql"
    if is_pg:  # a user who upgraded in place (same id) keeps their data; only the marker goes
        upgraded = set(
            session.scalars(
                text(
                    "select id::text from auth.users"
                    " where id = any(cast(:ids as uuid[])) and not is_anonymous"
                ),
                {"ids": ids},
            )
        )
        ids, kept = split_cleanup_targets(ids, upgraded)
        session.execute(delete(DemoUser).where(DemoUser.user_id.in_(kept)))
    for position in session.scalars(select(Position).where(Position.user_id.in_(ids))):
        session.delete(position)  # ORM cascade removes trades, cards, rules, reviews, alerts
    session.execute(delete(PushSubscription).where(PushSubscription.user_id.in_(ids)))
    session.execute(delete(DemoUser).where(DemoUser.user_id.in_(ids)))
    if is_pg and ids:
        session.execute(
            text("delete from auth.users where id = any(cast(:ids as uuid[])) and is_anonymous"),
            {"ids": ids},
        )
    return len(ids)
