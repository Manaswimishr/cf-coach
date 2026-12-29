"""Collects the training data. Safe to stop at any time and run again."""

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import Engine, exists, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.codeforces.client import CodeforcesClient, CodeforcesError, HandleNotFound
from app.models import Problem, User
from app.services.bulk import insert_rows
from app.services.problems import save_problemset
from app.services.sampling import band_for, choose_sample
from app.services.user_history import SaveCounts, save_user_history

logger = logging.getLogger(__name__)

# This many failures in a row means the API or the network is down, not that users are bad.
MAX_FAILURES_IN_A_ROW = 5

SAVE_ATTEMPTS = 3
REFRESH_AFTER = timedelta(days=7)
SECONDS_BEFORE_SAVING_AGAIN = 5


@dataclass
class RunResult:
    done: int = 0
    failed: int = 0
    not_found: int = 0
    stopped_early: bool = False


def prepare(engine: Engine, client: CodeforcesClient) -> None:
    """First run only: store the problem list and choose the users."""
    with Session(engine) as session:
        have_problems = session.scalar(select(exists().where(Problem.in_problemset)))
        have_sample = session.scalar(select(exists().where(User.source == "sampled")))

    if not have_problems:
        problemset = client.get_problemset()
        with Session(engine) as session, session.begin():
            count = save_problemset(session, problemset)
        logger.info("Saved %d problems.", count)

    if not have_sample:
        sample = choose_sample(client.get_rated_users())
        with Session(engine) as session, session.begin():
            save_sample(session, sample)
        logger.info("Chose %d users.", len(sample))


def save_sample(session: Session, sample) -> None:
    statement = pg_insert(User)
    insert_rows(
        session,
        # Someone already looked up in the app can be drawn too. They become "sampled" and are
        # collected again, so that all training data comes from the same period.
        statement.on_conflict_do_update(
            index_elements=[func.lower(User.handle)],
            set_={
                name: statement.excluded[name]
                for name in ("rating", "max_rating", "source", "band", "sample_order", "fetch_status")
            },
        ),
        [
            {
                "handle": user.handle,
                "rating": user.rating,
                "max_rating": user.max_rating,
                "source": "sampled",
                "band": band_for(user.rating),
                "sample_order": order,
                "fetch_status": "pending",
            }
            for order, user in enumerate(sample, start=1)
        ],
    )


def start_refresh(engine: Engine, client: CodeforcesClient, now: datetime) -> int:
    """Mark the collected users of the sample as "to be collected again". Returns how many.

    Users collected in the last days are left out. So the same command continues a refresh that was
    stopped, instead of starting again. The old history stays until the new one is saved.
    """
    problemset = client.get_problemset()  # new problems, new ratings
    with Session(engine) as session, session.begin():
        save_problemset(session, problemset)
        return session.execute(
            update(User)
            .where(
                User.source == "sampled",
                User.fetch_status == "done",
                User.fetched_at < now - REFRESH_AFTER,
            )
            .values(fetch_status="pending")
        ).rowcount


def users_to_collect(engine: Engine, limit: int | None, retry_failed: bool) -> list[int]:
    """Ids of users still to fetch. A limit of 5 always means the FIRST 5 users of the sample,
    so running the same command again has nothing left to do."""
    statuses = ["pending", "failed"] if retry_failed else ["pending"]
    query = (
        select(User.id)
        .where(User.source == "sampled", User.fetch_status.in_(statuses))
        .order_by(User.sample_order)
    )
    if limit is not None:
        query = query.where(User.sample_order <= limit)
    with Session(engine) as session:
        return list(session.scalars(query))


def collect(engine: Engine, client: CodeforcesClient, user_ids: list[int]) -> RunResult:
    result = RunResult()
    failures_in_a_row = 0
    started = time.monotonic()

    for number, user_id in enumerate(user_ids, start=1):
        try:
            message = collect_user(engine, client, user_id)
            result.done += 1
            failures_in_a_row = 0
        except HandleNotFound as error:
            mark(engine, user_id, "not_found", str(error))
            message = f"NOT FOUND: {error}"
            result.not_found += 1
            failures_in_a_row = 0
        except CodeforcesError as error:
            mark(engine, user_id, "failed", str(error))
            message = f"FAILED: {error}"
            result.failed += 1
            failures_in_a_row += 1

        seconds_per_user = (time.monotonic() - started) / number
        remaining = timedelta(seconds=round(seconds_per_user * (len(user_ids) - number)))
        logger.info(
            "[%d/%d] %s | failed %d | time left %s",
            number, len(user_ids), message, result.failed, remaining,
        )  # fmt: skip

        if failures_in_a_row == MAX_FAILURES_IN_A_ROW:
            result.stopped_early = True
            break
    return result


def collect_user(engine: Engine, client: CodeforcesClient, user_id: int) -> str:
    """Fetch one user and save everything in one transaction, so it is all or nothing."""
    with Session(engine) as session:
        handle = session.scalar(select(User.handle).where(User.id == user_id))

    # Both requests finish before the transaction starts, so it stays short.
    submissions = client.get_submissions(handle)
    rating_changes = client.get_rating_changes(handle)

    counts = save_with_retries(engine, user_id, submissions, rating_changes)
    return (
        f"{handle}: {counts.saved} submissions, {len(rating_changes)} rating changes "
        f"(skipped {counts.team} team, {counts.no_contest} without contest)"
    )


def save_with_retries(engine: Engine, user_id: int, submissions, rating_changes) -> SaveCounts:
    """Save one user. If the database connection breaks, try again with a new one.

    This is safe because a broken connection undoes the whole transaction.
    """
    for attempt in range(1, SAVE_ATTEMPTS + 1):
        try:
            with Session(engine) as session, session.begin():
                user = session.get_one(User, user_id)
                return save_user_history(session, user, submissions, rating_changes)
        except OperationalError as error:
            if attempt == SAVE_ATTEMPTS:
                raise
            logger.warning("Database connection problem: %s. Trying again.", error.orig)
            time.sleep(SECONDS_BEFORE_SAVING_AGAIN)


def mark(engine: Engine, user_id: int, status: str, error: str) -> None:
    with Session(engine) as session, session.begin():
        session.execute(
            update(User).where(User.id == user_id).values(fetch_status=status, last_error=error)
        )
