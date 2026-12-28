"""Stores the official problem list and links Div1/Div2 twins."""

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, aliased

from app.codeforces.schemas import ApiProblemset
from app.models import Problem


def save_problemset(session: Session, problemset: ApiProblemset) -> int:
    """Insert or update all listed problems and return how many there are. The caller commits."""
    solved = {(s.contest_id, s.index): s.solved_count for s in problemset.problem_statistics}
    rows = [
        {
            "contest_id": p.contest_id,
            "index": p.index,
            "name": p.name,
            "rating": p.rating,
            "tags": p.tags,
            "solved_count": solved.get((p.contest_id, p.index)),
            "in_problemset": True,
        }
        for p in problemset.problems
        if p.contest_id is not None
    ]
    statement = pg_insert(Problem)
    session.execute(
        statement.on_conflict_do_update(
            index_elements=["contest_id", "index"],
            set_={
                name: statement.excluded[name]
                for name in ("name", "rating", "tags", "solved_count", "in_problemset")
            }
            # A listed problem is always its own original.
            | {"canonical_problem_id": None},
        ),
        rows,
    )
    return len(rows)


def link_twins(session: Session) -> list[tuple[Problem, Problem]]:
    """Link each unlisted problem to its listed Div1/Div2 twin and return all linked pairs.

    When one problem is used in two contests held together, problemset.problems lists it under
    only one of them. So a twin is an unlisted problem and a listed problem with the same name,
    in contests next to each other, whose ratings do not disagree. Two listed problems are never
    twins: 515B and 516E have the same name but are different problems.
    """
    unlisted = aliased(Problem)
    listed = aliased(Problem)
    matches = session.execute(
        select(unlisted, listed)
        .join(listed, unlisted.name == listed.name)
        .where(
            unlisted.in_problemset.is_(False),
            listed.in_problemset.is_(True),
            or_(
                listed.contest_id == unlisted.contest_id + 1,
                listed.contest_id == unlisted.contest_id - 1,
            ),
            or_(
                unlisted.rating.is_(None),
                listed.rating.is_(None),
                unlisted.rating == listed.rating,
            ),
        )
        .order_by(unlisted.contest_id, unlisted.index)
    ).all()

    candidates: dict[int, list[tuple[Problem, Problem]]] = {}
    for twin, original in matches:
        candidates.setdefault(twin.id, []).append((twin, original))

    pairs = []
    for options in candidates.values():
        if len(options) == 1:  # with two possible originals we cannot tell, so do not guess
            twin, original = options[0]
            twin.canonical_problem_id = original.id
            pairs.append((twin, original))
    return pairs
