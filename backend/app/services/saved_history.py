"""What we keep for the owner of a handle: revisit clicks and earlier recommendations."""

from collections import defaultdict
from datetime import UTC, date, datetime

from sqlalchemy import delete, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Problem, RevisitClick, RevisitSkip, SavedRecommendation
from app.services.recommendations import Recommendations

HISTORY_DAYS = 30


def load_clicks(session: Session, claim_id: int) -> dict[int, list[datetime]]:
    clicks = defaultdict(list)
    query = select(RevisitClick.problem_id, RevisitClick.clicked_at)
    for problem_id, clicked_at in session.execute(query.where(RevisitClick.claim_id == claim_id)):
        clicks[problem_id].append(clicked_at)
    return clicks


def load_skips(session: Session, claim_id: int) -> set[int]:
    query = select(RevisitSkip.problem_id).where(RevisitSkip.claim_id == claim_id)
    return set(session.scalars(query))


def find_problem_ids(session: Session, keys: list[str]) -> dict[str, int]:
    """Our ids for keys such as "4-A". Unknown keys are left out."""
    pairs = {}
    for key in keys:
        contest_id, _, index = key.partition("-")
        # Up to 9 digits: larger numbers do not fit in the column.
        if contest_id.isascii() and contest_id.isdigit() and len(contest_id) <= 9 and index:
            pairs[(int(contest_id), index)] = key
    if not pairs:
        return {}
    rows = session.execute(
        select(Problem.contest_id, Problem.index, Problem.id).where(
            tuple_(Problem.contest_id, Problem.index).in_(list(pairs))
        )
    )
    return {pairs[(contest_id, index)]: id_ for contest_id, index, id_ in rows}


def add_click(session: Session, claim_id: int, problem_id: int, clicked_at: datetime) -> None:
    session.execute(
        insert(RevisitClick)
        .values(claim_id=claim_id, problem_id=problem_id, clicked_at=clicked_at)
        .on_conflict_do_nothing()  # importing the same clicks twice changes nothing
    )


def add_skip(session: Session, claim_id: int, problem_id: int) -> None:
    session.execute(
        insert(RevisitSkip)
        .values(claim_id=claim_id, problem_id=problem_id)
        .on_conflict_do_nothing()
    )


def remove_skip(session: Session, claim_id: int, problem_id: int) -> None:
    session.execute(
        delete(RevisitSkip).where(
            RevisitSkip.claim_id == claim_id, RevisitSkip.problem_id == problem_id
        )
    )


def import_clicks(
    session: Session, claim_id: int, done: dict[str, list[datetime]], skipped: list[str]
) -> None:
    """Take over what a browser remembered before accounts existed."""
    now = datetime.now(UTC)
    problem_ids = find_problem_ids(session, [*done, *skipped])
    for key, times in done.items():
        if key in problem_ids:
            for time in times:
                if time <= now:
                    add_click(session, claim_id, problem_ids[key], time)
    for key in skipped:
        if key in problem_ids:
            add_skip(session, claim_id, problem_ids[key])


def save_recommendations(
    session: Session, claim_id: int, today: date, shown: Recommendations
) -> None:
    """Keep the first lists of each day. Later visits on the same day change nothing."""
    saved_today = select(SavedRecommendation.claim_id).where(
        SavedRecommendation.claim_id == claim_id, SavedRecommendation.shown_on == today
    )
    if session.scalar(saved_today.limit(1)) is not None:
        return
    rows = [
        {
            "claim_id": claim_id,
            "shown_on": today,
            "tab": tab,
            "position": position,
            "problem_id": item.problem.id,
            "reason": item.reason,
            "solve_chance": item.solve_chance,
        }
        for tab in ("for_you", "focus_areas", "stretch")
        for position, item in enumerate(getattr(shown, tab).problems, start=1)
    ]
    if rows:  # at most 30
        # Two tabs of the browser may do this at the same time.
        session.execute(insert(SavedRecommendation).values(rows).on_conflict_do_nothing())


def load_earlier(
    session: Session, claim_id: int, today: date
) -> list[tuple[SavedRecommendation, Problem]]:
    """The last 30 days with saved lists, the newest first. Today is not "earlier"."""
    days = (
        select(SavedRecommendation.shown_on)
        .where(SavedRecommendation.claim_id == claim_id, SavedRecommendation.shown_on < today)
        .distinct()
        .order_by(SavedRecommendation.shown_on.desc())
        .limit(HISTORY_DAYS)
    )
    query = (
        select(SavedRecommendation, Problem)
        .join(Problem, Problem.id == SavedRecommendation.problem_id)
        .where(SavedRecommendation.claim_id == claim_id, SavedRecommendation.shown_on.in_(days))
        .order_by(
            SavedRecommendation.shown_on.desc(),
            SavedRecommendation.tab,
            SavedRecommendation.position,
        )
    )
    return [tuple(row) for row in session.execute(query)]
