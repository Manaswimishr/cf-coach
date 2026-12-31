"""Recommendations and the revisit list. Only the verified owner of the handle may use them."""

from datetime import UTC, date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy.orm import Session

from app.api.access import Refused, require_owner
from app.api.problems import ProblemResponse, problem_response
from app.api.profile import PRIVATE_ERRORS, get_stored_user, get_zone
from app.db import get_session
from app.models import HandleClaim, User
from app.services import saved_history
from app.services.recommendations import RecommendationList, load_recommender, recommend_for
from app.services.revisit import RevisitItem, find_revisits

private = APIRouter(prefix="/users/{handle}", dependencies=[Depends(require_owner)])

MAX_REVISITS = 50  # in one answer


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


class EarlierRecommendation(BaseModel):
    shown_on: date
    tab: str
    problem: ProblemResponse


class ClickImport(BaseModel):
    """What a browser remembered before accounts existed. Problems are named like "4-A"."""

    done: dict[str, Annotated[list[AwareDatetime], Field(max_length=100)]] = Field(
        default={}, max_length=1000
    )
    skipped: list[str] = Field(default=[], max_length=1000)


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


@private.get("/recommendations", responses=PRIVATE_ERRORS)
def recommendations(
    zone: ZoneInfo = Depends(get_zone),
    claim: HandleClaim = Depends(require_owner),
    user: User = Depends(get_stored_user),
    session: Session = Depends(get_session),
) -> RecommendationsResponse:
    data, model = load_recommender(session)
    result = recommend_for(session, data, model, user, datetime.now(UTC))
    saved_history.save_recommendations(session, claim.id, datetime.now(zone).date(), result)
    session.commit()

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


@private.get("/recommendations/earlier", responses=PRIVATE_ERRORS)
def earlier_recommendations(
    zone: ZoneInfo = Depends(get_zone),
    claim: HandleClaim = Depends(require_owner),
    session: Session = Depends(get_session),
) -> list[EarlierRecommendation]:
    today = datetime.now(zone).date()
    return [
        EarlierRecommendation(
            shown_on=saved.shown_on, tab=saved.tab, problem=problem_response(problem)
        )
        for saved, problem in saved_history.load_earlier(session, claim.id, today)
    ]


@private.get("/revisit", responses=PRIVATE_ERRORS)
def revisit(
    claim: HandleClaim = Depends(require_owner),
    user: User = Depends(get_stored_user),
    session: Session = Depends(get_session),
) -> RevisitResponse:
    now = datetime.now(UTC)
    items = find_revisits(session, user.id, saved_history.load_clicks(session, claim.id))
    skipped_ids = saved_history.load_skips(session, claim.id)
    skipped = [item for item in items if item.problem.id in skipped_ids]
    active = [item for item in items if item.problem.id not in skipped_ids]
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


def get_problem_id(key: str, session: Session = Depends(get_session)) -> int:
    """The problem in an address such as /revisit/4-A/done."""
    problem_id = saved_history.find_problem_ids(session, [key]).get(key)
    if problem_id is None:
        raise Refused(404, "problem_not_found", f"There is no problem '{key}'.")
    return problem_id


@private.post("/revisit/{key}/done", status_code=204, responses=PRIVATE_ERRORS)
def done(
    problem_id: int = Depends(get_problem_id),
    claim: HandleClaim = Depends(require_owner),
    session: Session = Depends(get_session),
) -> None:
    saved_history.add_click(session, claim.id, problem_id, datetime.now(UTC))
    session.commit()


@private.put("/revisit/{key}/skip", status_code=204, responses=PRIVATE_ERRORS)
def skip(
    problem_id: int = Depends(get_problem_id),
    claim: HandleClaim = Depends(require_owner),
    session: Session = Depends(get_session),
) -> None:
    saved_history.add_skip(session, claim.id, problem_id)
    session.commit()


@private.delete("/revisit/{key}/skip", status_code=204, responses=PRIVATE_ERRORS)
def put_back(
    problem_id: int = Depends(get_problem_id),
    claim: HandleClaim = Depends(require_owner),
    session: Session = Depends(get_session),
) -> None:
    saved_history.remove_skip(session, claim.id, problem_id)
    session.commit()


@private.post("/revisit/import", status_code=204, responses=PRIVATE_ERRORS)
def import_clicks(
    clicks: ClickImport,
    claim: HandleClaim = Depends(require_owner),
    session: Session = Depends(get_session),
) -> None:
    saved_history.import_clicks(session, claim.id, clicks.done, clicks.skipped)
    session.commit()
