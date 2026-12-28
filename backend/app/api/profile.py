"""The three endpoints behind the profile page."""

from datetime import UTC, datetime, timedelta
from functools import lru_cache
from statistics import mean

import httpx2
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.codeforces.client import CodeforcesClient
from app.codeforces.rate_limiter import RateLimiter
from app.db import get_engine, get_session
from app.models import RatingChange, Submission, User
from app.services.profile import get_user_id, load_attempts
from app.services.topics import Label, summarize_problems, topic_stats

router = APIRouter(prefix="/users/{handle}")


class NoSubmissions(Exception):
    """The user exists, but there is nothing to analyse."""


class ErrorResponse(BaseModel):
    code: str
    message: str


class SummaryResponse(BaseModel):
    handle: str
    rating: int | None
    max_rating: int | None
    contests: int
    submissions: int
    attempted: int
    solved: int
    solved_last_30_days: int
    average_solved_rating: int | None
    fetched_at: datetime


class TopicResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)  # can be built from a TopicStats object

    tag: str
    attempted: int
    solved: int
    solve_rate: float
    average_solved_rating: float | None
    average_wrong_attempts: float | None
    score: float | None
    label: Label


class RatingPoint(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    contest_id: int
    updated_at: datetime
    old_rating: int
    new_rating: int


@lru_cache
def get_client() -> CodeforcesClient:
    """One shared client. It gives up sooner than the collector, because a person is waiting."""
    return CodeforcesClient(
        RateLimiter(get_engine()), http=httpx2.Client(timeout=30), max_attempts=2
    )


def get_profile_user(
    handle: str,
    engine: Engine = Depends(get_engine),
    client: CodeforcesClient = Depends(get_client),
    session: Session = Depends(get_session),
) -> User:
    """Shared by all three endpoints: the user, with fresh data and at least one submission."""
    user = session.get_one(User, get_user_id(engine, client, handle))
    if session.scalar(select(Submission.id).where(Submission.user_id == user.id).limit(1)) is None:
        raise NoSubmissions(f"{user.handle} has no individual submissions yet.")
    return user


ERRORS = {404: {"model": ErrorResponse}, 503: {"model": ErrorResponse}}


@router.get("/summary", responses=ERRORS)
def summary(
    user: User = Depends(get_profile_user), session: Session = Depends(get_session)
) -> SummaryResponse:
    attempts = load_attempts(session, user.id)
    results = summarize_problems(attempts)
    solved = [result for result in results if result.solved_at is not None]
    solved_ratings = [r.problem_rating for r in solved if r.problem_rating is not None]
    month_ago = datetime.now(UTC) - timedelta(days=30)
    contests = session.scalar(
        select(func.count()).select_from(RatingChange).where(RatingChange.user_id == user.id)
    )
    return SummaryResponse(
        handle=user.handle,
        rating=user.rating,
        max_rating=user.max_rating,
        contests=contests,
        submissions=len(attempts),
        attempted=len(results),
        solved=len(solved),
        solved_last_30_days=sum(result.solved_at >= month_ago for result in solved),
        average_solved_rating=round(mean(solved_ratings)) if solved_ratings else None,
        fetched_at=user.fetched_at,
    )


@router.get("/topics", responses=ERRORS)
def topics(
    user: User = Depends(get_profile_user), session: Session = Depends(get_session)
) -> list[TopicResponse]:
    results = summarize_problems(load_attempts(session, user.id))
    return [TopicResponse.model_validate(t) for t in topic_stats(results, user.rating)]


@router.get("/rating-history", responses=ERRORS)
def rating_history(
    user: User = Depends(get_profile_user), session: Session = Depends(get_session)
) -> list[RatingPoint]:
    changes = session.scalars(
        select(RatingChange)
        .where(RatingChange.user_id == user.id)
        .order_by(RatingChange.updated_at, RatingChange.contest_id)
    )
    return [RatingPoint.model_validate(change) for change in changes]
