"""Turns one user's API data into database rows."""

from bisect import bisect_right
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import BigInteger, cast, delete, func, insert, select, tuple_
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.codeforces.schemas import ApiProblem, ApiRatingChange, ApiSubmission
from app.models import Problem, RatingChange, Submission, User


@dataclass
class SaveCounts:
    saved: int
    team: int  # skipped: written by a team
    no_contest: int  # skipped: the problem has no contestId


def from_unix(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


class RatingTimeline:
    """Answers "what was this user's rating at time T?" without looking into the future."""

    def __init__(self, changes: list[ApiRatingChange]):
        ordered = sorted(changes, key=lambda change: change.rating_update_time_seconds)
        self.times = [change.rating_update_time_seconds for change in ordered]
        self.ratings = [change.new_rating for change in ordered]

    def rating_at(self, time_seconds: int) -> int | None:
        # Number of changes at or before this time, found by binary search.
        changes_so_far = bisect_right(self.times, time_seconds)
        return self.ratings[changes_so_far - 1] if changes_so_far > 0 else None


def save_user_history(
    session: Session,
    user: User,
    submissions: list[ApiSubmission],
    rating_changes: list[ApiRatingChange],
) -> SaveCounts:
    """Replace the user's stored history and mark them done. The caller commits."""
    solo = [s for s in submissions if not s.author.is_team]
    usable = [s for s in solo if s.problem.contest_id is not None]

    # Lock the user, so two processes cannot save the same user at the same time.
    session.execute(select(User.id).where(User.id == user.id).with_for_update())
    # Delete then insert: saving the same user twice gives the same rows, never duplicates.
    session.execute(delete(Submission).where(Submission.user_id == user.id))
    session.execute(delete(RatingChange).where(RatingChange.user_id == user.id))

    remove_renamed_copies(session, user, [s.id for s in usable])

    problem_ids = find_or_create_problems(session, [s.problem for s in usable])
    timeline = RatingTimeline(rating_changes)

    if usable:
        session.execute(
            insert(Submission),
            [
                {
                    "id": s.id,
                    "user_id": user.id,
                    "problem_id": problem_ids[(s.problem.contest_id, s.problem.index)],
                    "created_at": from_unix(s.creation_time_seconds),
                    "verdict": s.verdict,
                    "language": s.programming_language,
                    "participant_type": s.author.participant_type,
                    "passed_test_count": s.passed_test_count,
                    "time_ms": s.time_consumed_millis,
                    "memory_bytes": s.memory_consumed_bytes,
                    "rating_at_submission": timeline.rating_at(s.creation_time_seconds),
                }
                for s in usable
            ],
        )
    if rating_changes:
        session.execute(
            insert(RatingChange),
            [
                {
                    "user_id": user.id,
                    "contest_id": change.contest_id,
                    "updated_at": from_unix(change.rating_update_time_seconds),
                    "old_rating": change.old_rating,
                    "new_rating": change.new_rating,
                }
                for change in rating_changes
            ],
        )

    user.fetch_status = "done"
    user.fetched_at = datetime.now(UTC)
    user.last_error = None
    return SaveCounts(
        saved=len(usable),
        team=len(submissions) - len(solo),
        no_contest=len(solo) - len(usable),
    )


def remove_renamed_copies(session: Session, user: User, submission_ids: list[int]) -> None:
    """Delete looked-up users who own the same submissions: the same person under a new handle.

    Without this, saving would fail, because a submission id can be stored only once.
    """
    copies = list(
        session.scalars(
            select(Submission.user_id)
            .join(User, User.id == Submission.user_id)
            .where(
                # One array instead of IN (...), which fails above 65,535 values.
                Submission.id == func.any(cast(submission_ids, ARRAY(BigInteger))),
                User.id != user.id,
                User.source == "on_demand",
            )
            .distinct()
        )
    )
    if copies:
        session.execute(delete(Submission).where(Submission.user_id.in_(copies)))
        session.execute(delete(RatingChange).where(RatingChange.user_id.in_(copies)))
        session.execute(delete(User).where(User.id.in_(copies)))


def find_or_create_problems(
    session: Session, problems: list[ApiProblem]
) -> dict[tuple[int, str], int]:
    """Return {(contest_id, index): our problem id}, adding unlisted problems when needed."""
    # Many submissions share a problem. Sorting gives every process the same insert order,
    # which prevents deadlocks.
    unique = {(p.contest_id, p.index): p for p in problems}
    keys = sorted(unique)
    if not keys:
        return {}

    session.execute(
        # A problem we already have is left as it is.
        pg_insert(Problem).on_conflict_do_nothing(index_elements=["contest_id", "index"]),
        [
            {
                "contest_id": contest_id,
                "index": index,
                "name": unique[(contest_id, index)].name,
                "rating": unique[(contest_id, index)].rating,
                "tags": unique[(contest_id, index)].tags,
                "in_problemset": False,
            }
            for contest_id, index in keys
        ],
    )

    ids = {}
    # In groups of 1000, because PostgreSQL limits the number of values in one query.
    for start in range(0, len(keys), 1000):
        rows = session.execute(
            select(Problem.contest_id, Problem.index, Problem.id).where(
                tuple_(Problem.contest_id, Problem.index).in_(keys[start : start + 1000])
            )
        )
        ids.update({(contest_id, index): id_ for contest_id, index, id_ in rows})
    return ids
