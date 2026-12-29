"""The baseline recommender: popular problems of the right difficulty, focus areas first.

Every function gets its information as it was at one moment, the cutoff. In an evaluation this is a
date in the past, so nothing that happened later can influence a recommendation.
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.models import Problem, Submission, User
from app.services.topics import NOT_AN_ATTEMPT

RECOMMENDATIONS = 10
# The easiest and hardest ratings that Codeforces gives to problems
MIN_PROBLEM_RATING = 800
MAX_PROBLEM_RATING = 3500
# We do not store contest dates. A problem that somebody tried this long before the cutoff surely
# existed by then, and Codeforces has had time to give it a rating.
MIN_PROBLEM_AGE = timedelta(days=14)


@dataclass(frozen=True)
class Candidate:
    problem_id: int
    rating: int
    tags: list[str]
    popularity: int  # number of sampled users who attempted it before the cutoff


def load_candidates(session: Session, cutoff: datetime) -> list[Candidate]:
    """Problems that could be recommended at the cutoff, most popular first.

    problems.solved_count is not used: it is today's number, so it contains the future.
    """
    submitted = aliased(Problem)
    canonical = aliased(Problem)  # twins count as one problem
    popularity = func.count(Submission.user_id.distinct())
    rows = session.execute(
        select(canonical.id, canonical.rating, canonical.tags, popularity)
        .select_from(Submission)
        .join(User, User.id == Submission.user_id)
        .join(submitted, submitted.id == Submission.problem_id)
        .join(canonical, canonical.id == func.coalesce(submitted.canonical_problem_id, submitted.id))
        .where(
            User.source == "sampled",
            User.fetch_status == "done",
            Submission.created_at < cutoff,
            # A verdict of NULL (still being judged) is never "not in" a list, so it is left out too.
            Submission.verdict.not_in([verdict for verdict in NOT_AN_ATTEMPT if verdict]),
            canonical.in_problemset,
            canonical.rating.is_not(None),
        )
        .group_by(canonical.id)
        .having(func.min(Submission.created_at) <= cutoff - MIN_PROBLEM_AGE)
        .order_by(popularity.desc(), canonical.id)
    )
    return [Candidate(*row) for row in rows]


def problems_in_range(
    candidates: list[Candidate],
    attempted: Collection[int],
    user_rating: int,
    rating_range: tuple[int, int],
) -> list[Candidate]:
    """Problems the user has not attempted, for example from 0 to 200 above their rating."""
    # Without this, a user rated 400 would get nothing: no problem is easier than 800.
    base = min(max(user_rating, MIN_PROBLEM_RATING), MAX_PROBLEM_RATING)
    lowest, highest = base + rating_range[0], base + rating_range[1]
    return [
        candidate
        for candidate in candidates
        if lowest <= candidate.rating <= highest and candidate.problem_id not in attempted
    ]


def recommend(
    candidates: list[Candidate],
    attempted: Collection[int],
    user_rating: int,
    focus_areas: Collection[str],
    rating_range: tuple[int, int],
) -> list[Candidate]:
    """Up to 10 problems in the rating range: focus areas first, then by popularity."""
    in_range = problems_in_range(candidates, attempted, user_rating, rating_range)
    focus = [c for c in in_range if any(tag in focus_areas for tag in c.tags)]
    others = [c for c in in_range if not any(tag in focus_areas for tag in c.tags)]
    # Both lists are still sorted by popularity.
    return (focus + others)[:RECOMMENDATIONS]
