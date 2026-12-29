"""Deletes copies of Codeforces histories that nobody needs any more."""

from datetime import datetime, timedelta

from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session

from app.models import HandleClaim, LoginSession, RatingChange, Submission, User

KEEP_LOOKUPS = timedelta(days=30)


def delete_old_lookups(session: Session, now: datetime) -> int:
    """Users who were only looked up, and not again for 30 days. The caller commits.

    Never the sample, and nobody who has verified the handle.
    """
    old = select(User.id).where(
        User.source == "on_demand",
        User.fetched_at < now - KEEP_LOOKUPS,
        ~exists().where(HandleClaim.user_id == User.id),
    )
    ids = list(session.scalars(old))
    for table in (Submission, RatingChange):
        session.execute(delete(table).where(table.user_id.in_(ids)))
    session.execute(delete(User).where(User.id.in_(ids)))
    session.execute(delete(LoginSession).where(LoginSession.expires_at < now))
    return len(ids)
