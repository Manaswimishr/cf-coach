"""The endpoints behind the recommendations and the revisit list.

Both are public until Phase 5.5. Then only the verified owner of the handle may see them.
"""

from datetime import UTC, date, datetime
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy.orm import Session

from app.api.profile import ERRORS, get_stored_user
from app.db import get_session
from app.models import Problem, User
from app.services.recommendations import RecommendationList, load_recommender, recommend_for
from app.services.revisit import RevisitItem, find_revisits, problem_key

router = APIRouter(prefix="/users/{handle}")

MAX_REVISITS = 50  # in one answer


class ProblemResponse(BaseModel):
    key: str
    name: str
    rating: int | None
    tags: list[str]
    url: str


class RecommendationResponse(BaseModel):
    problem: ProblemResponse
    reason: str
    solve_chance: str | None  # in words


class RecommendationListResponse(BaseModel):
    problems: list[RecommendationResponse]
    message: str | None  # why the list is empty


class RecommendationsResponse(BaseModel):
    data_until: date
    note: str | None
    for_you: RecommendationListResponse
    focus_areas: RecommendationListResponse
    stretch: RecommendationListResponse


class RevisitRequest(BaseModel):
    """What the browser remembers. Problems are named by their key, for example "4-A"."""

    done: dict[str, Annotated[list[AwareDatetime], Field(max_length=100)]] = Field(
        default={}, max_length=5000
    )
    skipped: list[str] = Field(default=[], max_length=5000)


class RevisitItemResponse(BaseModel):
    problem: ProblemResponse
    solved: bool
    failed_attempts: int
    last_attempt_at: datetime
    due_at: datetime


class RevisitResponse(BaseModel):
    due: list[RevisitItemResponse]  # at most 50, the most recently attempted first
    due_count: int
    later_count: int
    next_due_at: datetime | None  # of the problems that are not due yet
    skipped: list[RevisitItemResponse]


def problem_response(problem: Problem) -> ProblemResponse:
    return ProblemResponse(
        key=problem_key(problem),
        name=problem.name,
        rating=problem.rating,
        tags=[tag for tag in problem.tags if not tag.startswith("*")],
        url=f"https://codeforces.com/problemset/problem/{problem.contest_id}/{quote(problem.index)}",
    )


@router.get("/recommendations", responses=ERRORS)
def recommendations(
    user: User = Depends(get_stored_user), session: Session = Depends(get_session)
) -> RecommendationsResponse:
    data, model = load_recommender()
    result = recommend_for(session, data, model, user, datetime.now(UTC))

    def as_response(items: RecommendationList) -> RecommendationListResponse:
        return RecommendationListResponse(
            message=items.message,
            problems=[
                RecommendationResponse(
                    problem=problem_response(item.problem),
                    reason=item.reason,
                    solve_chance=item.solve_chance,
                )
                for item in items.problems
            ],
        )

    return RecommendationsResponse(
        data_until=result.data_until,
        note=result.note,
        for_you=as_response(result.for_you),
        focus_areas=as_response(result.focus_areas),
        stretch=as_response(result.stretch),
    )


# POST, because the browser sends what it remembers. Nothing is stored.
@router.post("/revisit", responses=ERRORS)
def revisit(
    reviews: RevisitRequest,
    user: User = Depends(get_stored_user),
    session: Session = Depends(get_session),
) -> RevisitResponse:
    now = datetime.now(UTC)
    items = find_revisits(session, user.id, reviews.done)
    skipped_keys = set(reviews.skipped)
    skipped = [item for item in items if problem_key(item.problem) in skipped_keys]
    active = [item for item in items if problem_key(item.problem) not in skipped_keys]
    due = [item for item in active if item.due_at <= now]
    later = [item.due_at for item in active if item.due_at > now]

    def as_response(items: list[RevisitItem]) -> list[RevisitItemResponse]:
        return [
            RevisitItemResponse(
                problem=problem_response(item.problem),
                solved=item.solved,
                failed_attempts=item.failed_attempts,
                last_attempt_at=item.last_attempt_at,
                due_at=item.due_at,
            )
            for item in items[:MAX_REVISITS]
        ]

    return RevisitResponse(
        due=as_response(due),
        due_count=len(due),
        later_count=len(later),
        next_due_at=min(later, default=None),
        skipped=as_response(skipped),
    )
