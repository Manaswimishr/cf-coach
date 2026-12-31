"""Finds a user for the profile page, fetching them from Codeforces when needed."""

import logging
import re
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session, aliased

from app.codeforces.client import CodeforcesClient, CodeforcesError, HandleNotFound
from app.codeforces.schemas import ApiRatingChange, ApiSubmission
from app.models import Problem, RatingChange, Submission, User
from app.services.cleanup import delete_old_lookups
from app.services.problems import link_twins, problemset_is_old, save_problemset
from app.services.topics import Attempt
from app.services.user_history import save_user_history

logger = logging.getLogger(__name__)

MAX_AGE = timedelta(hours=24)
HANDLE_PATTERN = re.compile(r"[A-Za-z0-9_.\-]{1,64}")


def get_user_id(
    engine: Engine,
    client: CodeforcesClient,
    handle: str,
    guard: AbstractContextManager = nullcontext(),
) -> int:
    """Return our id for this user. Their stored data is less than 24 hours old afterwards.

    `guard` is entered only if we have to ask Codeforces. It can refuse, by raising an error.
    """
    if not HANDLE_PATTERN.fullmatch(handle):
        raise HandleNotFound(f"'{handle}' is not a valid handle")

    with Session(engine) as session:
        if (user_id := find_fresh_user(session, handle)) is not None:
            return user_id

    # The page asks for several things about one user at the same time. This lock lets the
    # first request fetch the user while the others wait. The lock is only for this handle.
    with guard, engine.begin() as connection:
        connection.execute(
            select(func.pg_advisory_xact_lock(func.hashtext(f"handle:{handle.lower()}")))
        )
        with Session(engine) as session:  # look again: another request may just have saved them
            if (user_id := find_fresh_user(session, handle)) is not None:
                return user_id
        return fetch_user(engine, client, handle)


def find_fresh_user(session: Session, handle: str) -> int | None:
    return session.scalar(
        select(User.id).where(
            func.lower(User.handle) == handle.lower(),
            User.fetch_status == "done",
            User.fetched_at > datetime.now(UTC) - MAX_AGE,
        )
    )


def fetch_user(engine: Engine, client: CodeforcesClient, handle: str) -> int:
    submissions = client.get_submissions(handle)
    rating_changes = client.get_rating_changes(handle)
    refresh_problemset(engine, client)

    with Session(engine) as session, session.begin():
        user = find_stored_user(session, handle, submissions)
        if user is None:
            # Not part of the random sample, so this user must never be used for training.
            user = User(handle=handle, source="on_demand")
            session.add(user)
        update_user_details(user, submissions, rating_changes)
        session.flush()  # gives a new user their id
        save_user_history(session, user, submissions, rating_changes)
        link_twins(session)
        return user.id


def find_stored_user(
    session: Session, handle: str, submissions: list[ApiSubmission]
) -> User | None:
    user = session.scalar(select(User).where(func.lower(User.handle) == handle.lower()))
    if user is not None:
        return user
    # The user may have changed their handle. Submission ids never change, so whoever owns
    # these submissions in our database is the same person.
    solo_ids = [s.id for s in submissions if not s.author.is_team]
    return session.scalar(
        select(User)
        .join(Submission, Submission.user_id == User.id)
        .where(Submission.id.in_(solo_ids[:1000]))
        .limit(1)
    )


def update_user_details(
    user: User, submissions: list[ApiSubmission], rating_changes: list[ApiRatingChange]
) -> None:
    # Codeforces returns the handle in its official spelling, whatever the visitor typed.
    solo = [s for s in submissions if not s.author.is_team]
    if solo:
        user.handle = solo[0].author.members[0].handle
    if rating_changes:
        latest = max(rating_changes, key=lambda change: change.rating_update_time_seconds)
        user.rating = latest.new_rating
        user.max_rating = max(change.new_rating for change in rating_changes)


def refresh_problemset(engine: Engine, client: CodeforcesClient) -> None:
    """Once a day, get new problems and new problem ratings. Old lookups are deleted then too."""
    with Session(engine) as session:
        if not problemset_is_old(session):
            return
    try:
        problemset = client.get_problemset()
    except CodeforcesError:
        # An old list is good enough to show the profile. The next lookup tries again.
        logger.exception("Could not refresh the problem list")
        return
    with Session(engine) as session, session.begin():
        save_problemset(session, problemset)
        delete_old_lookups(session, datetime.now(UTC))


def load_attempts(
    session: Session, user_id: int, before: datetime | None = None
) -> list[Attempt]:
    """Submissions of a user, oldest first, with twins replaced by the original problem.

    With `before`, later submissions are not even read, so they cannot leak into a result.
    """
    submitted = aliased(Problem)
    canonical = aliased(Problem)
    query = (
        select(
            canonical.id,
            canonical.rating,
            canonical.tags,
            Submission.verdict,
            Submission.created_at,
            Submission.rating_at_submission,
        )
        .join(submitted, submitted.id == Submission.problem_id)
        .join(canonical, canonical.id == func.coalesce(submitted.canonical_problem_id, submitted.id))
        .where(Submission.user_id == user_id)
        .order_by(Submission.created_at, Submission.id)
    )
    if before is not None:
        query = query.where(Submission.created_at < before)
    return [Attempt(*row) for row in session.execute(query)]


def rating_before(session: Session, user_id: int, before: datetime) -> int | None:
    """The user's rating as it was at that moment. None before their first rated contest."""
    return session.scalar(
        select(RatingChange.new_rating)
        .where(RatingChange.user_id == user_id, RatingChange.updated_at < before)
        .order_by(RatingChange.updated_at.desc())
        .limit(1)
    )
