"""Loads everything the models need from the database into NumPy arrays.

One row, called a "pair", is one user and one problem: when they first tried it and when they first
solved it. That is much smaller than all submissions, and every feature can be calculated from it.
"""

import sys
from dataclasses import dataclass
from datetime import datetime

import numpy as np
from sqlalchemy import Integer, func, select
from sqlalchemy.dialects.postgresql import ARRAY, aggregate_order_by
from sqlalchemy.orm import Session

from app.models import Problem, RatingChange, Submission, User
from app.services.topics import NOT_AN_ATTEMPT

USERS_PER_QUERY = 100  # small parts, so that neither Python nor PostgreSQL needs much memory
NEVER = 2**62  # the "time" of something that did not happen
DAY = 24 * 60 * 60


@dataclass
class History:
    """Users and problems are numbered from 0. Times are seconds since 1970."""

    user_ids: np.ndarray  # our database ids, one entry per user
    # One entry per problem
    problem_ids: np.ndarray
    problem_rating: np.ndarray  # NaN when unrated
    listed: np.ndarray
    tag_names: list[str]
    has_tag: np.ndarray  # table of problems and tags
    first_seen: np.ndarray  # first try by any sampled user
    # One entry per pair, sorted by user, then by time of the first try
    user: np.ndarray
    problem: np.ndarray
    tried_at: np.ndarray
    solved_at: np.ndarray  # NEVER when not solved
    rating_then: np.ndarray  # the user's rating at the first try, NaN before their first contest
    pair_start: np.ndarray  # the pairs of user u are pair_start[u] to pair_start[u + 1]
    # One entry per rating change, sorted by user, then by time
    change_time: np.ndarray
    change_rating: np.ndarray
    change_start: np.ndarray

    @property
    def user_count(self) -> int:
        return len(self.pair_start) - 1

    def pairs_of(self, user: int) -> slice:
        return slice(self.pair_start[user], self.pair_start[user + 1])

    def changes_of(self, user: int) -> slice:
        return slice(self.change_start[user], self.change_start[user + 1])


def load_history(session: Session, end: datetime, user_ids: list[int] | None = None) -> History:
    """Read these users, or all sampled users. Nothing from `end` or later is read."""
    problems = session.execute(
        select(Problem.id, Problem.rating, Problem.in_problemset, Problem.tags).order_by(Problem.id)
    ).all()
    problem_ids = np.array([row.id for row in problems])
    # "*special" marks a contest type, not a topic.
    tag_names = sorted({tag for row in problems for tag in row.tags if not tag.startswith("*")})
    has_tag = np.array([[tag in row.tags for tag in tag_names] for row in problems], dtype=bool)

    if user_ids is None:
        user_ids = session.scalars(
            select(User.id)
            .where(User.source == "sampled", User.fetch_status == "done")
            .order_by(User.id)
        ).all()
    pair_parts, change_parts = [], []
    for start in range(0, len(user_ids), USERS_PER_QUERY):
        ids = user_ids[start : start + USERS_PER_QUERY]
        pair_parts.append(as_table(session.execute(pairs_query(ids, end)), 5))
        change_parts.append(as_table(session.execute(changes_query(ids, end)), 3))
        if (start // USERS_PER_QUERY) % 5 == 4:
            print(f"  read {start + len(ids)}/{len(user_ids)} users", file=sys.stderr)
    pairs = np.concatenate(pair_parts)
    changes = np.concatenate(change_parts)

    user = np.searchsorted(user_ids, pairs[:, 0]).astype(np.int32)
    problem = np.searchsorted(problem_ids, pairs[:, 1]).astype(np.int32)
    tried_at = pairs[:, 2].astype(np.int64)
    first_seen = np.full(len(problem_ids), NEVER)
    np.minimum.at(first_seen, problem, tried_at)
    users = np.arange(len(user_ids) + 1)
    return History(
        user_ids=np.array(user_ids),
        problem_ids=problem_ids,
        problem_rating=np.array([row.rating or np.nan for row in problems], dtype=np.float32),
        listed=np.array([row.in_problemset for row in problems]),
        tag_names=tag_names,
        has_tag=has_tag,
        first_seen=first_seen,
        user=user,
        problem=problem,
        tried_at=tried_at,
        solved_at=np.where(np.isnan(pairs[:, 3]), NEVER, np.nan_to_num(pairs[:, 3])).astype(np.int64),
        rating_then=pairs[:, 4].astype(np.float32),
        pair_start=np.searchsorted(user, users),
        change_time=changes[:, 1].astype(np.int64),
        change_rating=changes[:, 2].astype(np.float32),
        change_start=np.searchsorted(np.searchsorted(user_ids, changes[:, 0]), users),
    )


def as_table(rows, columns: int) -> np.ndarray:
    """Numbers only, with NULL as NaN."""
    return np.array([tuple(row) for row in rows], dtype=np.float64).reshape(-1, columns)


def seconds(column):
    return func.extract("epoch", column)


def pairs_query(user_ids: list[int], end: datetime):
    """One row per user and problem. Twins count as the original problem."""
    problem_id = func.coalesce(Problem.canonical_problem_id, Problem.id)
    first_try = func.min(Submission.created_at)
    ratings = func.array_agg(
        aggregate_order_by(
            Submission.rating_at_submission, Submission.created_at, Submission.id
        ),
        type_=ARRAY(Integer),
    )
    return (
        select(
            Submission.user_id,
            problem_id,
            seconds(first_try),
            seconds(func.min(Submission.created_at).filter(Submission.verdict == "OK")),
            ratings[1],  # PostgreSQL counts from 1: the rating at the first try
        )
        .join(Problem, Problem.id == Submission.problem_id)
        .where(
            Submission.user_id.in_(user_ids),
            Submission.created_at < end,
            Submission.verdict.not_in([verdict for verdict in NOT_AN_ATTEMPT if verdict]),
        )
        .group_by(Submission.user_id, problem_id)
        .order_by(Submission.user_id, first_try, problem_id)
    )


def changes_query(user_ids: list[int], end: datetime):
    return (
        select(RatingChange.user_id, seconds(RatingChange.updated_at), RatingChange.new_rating)
        .where(RatingChange.user_id.in_(user_ids), RatingChange.updated_at < end)
        .order_by(RatingChange.user_id, RatingChange.updated_at)
    )
