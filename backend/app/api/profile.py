"""The endpoints behind the profile page.

Public: rating, rating history and solved counts. Everything else is on the `private` router.
"""

from collections import Counter
from contextlib import AbstractContextManager
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from statistics import mean
from zoneinfo import ZoneInfo

import httpx2
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.api.access import require_owner
from app.api.limits import lookup_guard
from app.codeforces.client import CodeforcesClient
from app.codeforces.rate_limiter import RateLimiter
from app.db import get_engine, get_session
from app.models import RatingChange, Submission, User
from app.services.activity import count_by_local_day, find_streaks, heatmap_start
from app.services.profile import get_user_id, load_attempts
from app.services.topics import Label, summarize_problems, topic_stats

router = APIRouter(prefix="/users/{handle}")  # public
# require_owner runs before anything else, so a stranger cannot even start a download.
private = APIRouter(prefix="/users/{handle}", dependencies=[Depends(require_owner)])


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
    solved: int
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


class DayCount(BaseModel):
    day: date
    submissions: int


class ActivityResponse(BaseModel):
    first_day: date  # the heatmap runs from here to today
    today: date
    days: list[DayCount]  # only days with submissions
    current_streak: int
    longest_streak: int  # over the whole history, not only the heatmap


class RatingCount(BaseModel):
    rating: int
    solved: int


class VerdictCount(BaseModel):
    verdict: str | None  # None: still being judged
    submissions: int


class BreakdownResponse(BaseModel):
    solved_by_rating: list[RatingCount]  # easiest first
    solved_unrated: int


class DetailsResponse(BaseModel):
    submissions: int
    attempted: int
    solved_last_30_days: int
    average_solved_rating: int | None
    verdicts: list[VerdictCount]  # most frequent first


@lru_cache
def get_client() -> CodeforcesClient:
    """One shared client. It gives up sooner than the collector, because a person is waiting."""
    return CodeforcesClient(
        RateLimiter(get_engine(), max_wait=20), http=httpx2.Client(timeout=30), max_attempts=2
    )


def get_stored_user(
    handle: str,
    engine: Engine = Depends(get_engine),
    client: CodeforcesClient = Depends(get_client),
    session: Session = Depends(get_session),
    guard: AbstractContextManager = Depends(lookup_guard),
) -> User:
    """The user, with data that is less than 24 hours old."""
    return session.get_one(User, get_user_id(engine, client, handle, guard))


def get_profile_user(
    user: User = Depends(get_stored_user), session: Session = Depends(get_session)
) -> User:
    """The same, for endpoints that need at least one submission."""
    if session.scalar(select(Submission.id).where(Submission.user_id == user.id).limit(1)) is None:
        raise NoSubmissions(f"{user.handle} has no individual submissions yet.")
    return user


ERRORS = {404: {"model": ErrorResponse}, 503: {"model": ErrorResponse}}
PRIVATE_ERRORS = {401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, **ERRORS}


@router.get("/summary", responses=ERRORS)
def summary(
    user: User = Depends(get_profile_user), session: Session = Depends(get_session)
) -> SummaryResponse:
    results = summarize_problems(load_attempts(session, user.id))
    contests = session.scalar(
        select(func.count()).select_from(RatingChange).where(RatingChange.user_id == user.id)
    )
    return SummaryResponse(
        handle=user.handle,
        rating=user.rating,
        max_rating=user.max_rating,
        contests=contests,
        solved=sum(result.solved_at is not None for result in results),
        fetched_at=user.fetched_at,
    )


@private.get("/details", responses=PRIVATE_ERRORS)
def details(
    user: User = Depends(get_profile_user), session: Session = Depends(get_session)
) -> DetailsResponse:
    attempts = load_attempts(session, user.id)
    results = summarize_problems(attempts)
    solved = [result for result in results if result.solved_at is not None]
    solved_ratings = [r.problem_rating for r in solved if r.problem_rating is not None]
    month_ago = datetime.now(UTC) - timedelta(days=30)
    verdicts = Counter(attempt.verdict for attempt in attempts)
    return DetailsResponse(
        submissions=len(attempts),
        attempted=len(results),
        solved_last_30_days=sum(result.solved_at >= month_ago for result in solved),
        average_solved_rating=round(mean(solved_ratings)) if solved_ratings else None,
        verdicts=[
            VerdictCount(verdict=verdict, submissions=count)
            for verdict, count in verdicts.most_common()
        ],
    )


@private.get("/topics", responses=PRIVATE_ERRORS)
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


def get_zone(timezone: str = "UTC") -> ZoneInfo:
    """Read ?timezone=Asia/Kolkata, the name that browsers report."""
    try:
        return ZoneInfo(timezone)
    except (KeyError, ValueError, OSError):  # unknown name, malformed name, name of a folder
        raise HTTPException(422, f"Unknown time zone '{timezone}'") from None


@private.get("/activity", responses=PRIVATE_ERRORS)
def activity(
    zone: ZoneInfo = Depends(get_zone),
    user: User = Depends(get_profile_user),
    session: Session = Depends(get_session),
) -> ActivityResponse:
    times = session.scalars(select(Submission.created_at).where(Submission.user_id == user.id))
    counts = count_by_local_day(times, zone)
    today = datetime.now(zone).date()
    first_day = heatmap_start(today)
    streaks = find_streaks(counts, today)
    return ActivityResponse(
        first_day=first_day,
        today=today,
        days=[
            DayCount(day=day, submissions=count)
            for day, count in sorted(counts.items())
            if day >= first_day
        ],
        current_streak=streaks.current,
        longest_streak=streaks.longest,
    )


@router.get("/breakdown", responses=ERRORS)
def breakdown(
    user: User = Depends(get_profile_user), session: Session = Depends(get_session)
) -> BreakdownResponse:
    # One result per canonical problem, so twins and repeated solutions count once.
    solved = Counter(
        result.problem_rating
        for result in summarize_problems(load_attempts(session, user.id))
        if result.solved_at is not None
    )
    unrated = solved.pop(None, 0)
    return BreakdownResponse(
        solved_by_rating=[
            RatingCount(rating=rating, solved=count) for rating, count in sorted(solved.items())
        ],
        solved_unrated=unrated,
    )
