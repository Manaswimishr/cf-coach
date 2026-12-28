"""Stores the official problem list and links Div1/Div2 twins."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, aliased

from app.codeforces.schemas import ApiProblemset
from app.models import Problem
from app.services.bulk import insert_rows

WIDE_TWIN_GAP = 40
PROBLEMSET_MAX_AGE = timedelta(hours=24)


def problemset_is_old(session: Session) -> bool:
    """True if the official problem list was never stored or not refreshed for 24 hours."""
    last_update = session.scalar(select(func.max(Problem.updated_at)))
    return last_update is None or datetime.now(UTC) - last_update > PROBLEMSET_MAX_AGE


def save_problemset(session: Session, problemset: ApiProblemset) -> int:
    """Insert or update all listed problems and return how many there are. The caller commits."""
    solved = {(s.contest_id, s.index): s.solved_count for s in problemset.problem_statistics}
    now = datetime.now(UTC)
    rows = [
        {
            "contest_id": p.contest_id,
            "index": p.index,
            "name": p.name,
            "rating": p.rating,
            "tags": p.tags,
            "solved_count": solved.get((p.contest_id, p.index)),
            "in_problemset": True,
            "updated_at": now,
        }
        for p in problemset.problems
        if p.contest_id is not None
    ]
    statement = pg_insert(Problem)
    insert_rows(
        session,
        statement.on_conflict_do_update(
            index_elements=["contest_id", "index"],
            set_={
                name: statement.excluded[name]
                for name in (
                    "name", "rating", "tags", "solved_count", "in_problemset", "updated_at"
                )  # fmt: skip
            }
            # A listed problem is always its own original.
            | {"canonical_problem_id": None},
        ),
        rows,
    )
    return len(rows)


@dataclass
class TwinPair:
    twin: Problem  # the unlisted copy
    original: Problem  # the listed problem it is linked to
    rule: str  # "adjacent" or "wide"


def link_twins(session: Session) -> list[TwinPair]:
    """Link each unlisted problem to its listed twin and return all linked pairs.

    When one problem is used in several contests, problemset.problems lists it only once. So a
    twin is always one unlisted and one listed problem with the same name. Two listed problems are
    never twins: 515B and 516E have the same name but are different problems.

    A name alone is not enough, so one of these rules must also hold:
    - adjacent: the contest ids differ by 1, and the ratings do not disagree
      (either rating may be missing).
    - wide: the contest ids differ by up to 40, and both ratings are known and equal.
      Only tried when no adjacent problem matches.
    """
    unlisted = aliased(Problem)
    listed = aliased(Problem)
    rows = session.execute(
        select(unlisted, listed)
        .join(listed, unlisted.name == listed.name)
        .where(
            unlisted.in_problemset.is_(False),
            listed.in_problemset.is_(True),
            func.abs(unlisted.contest_id - listed.contest_id) <= WIDE_TWIN_GAP,
        )
        .order_by(unlisted.contest_id, unlisted.index)
    ).all()

    candidates: dict[Problem, list[Problem]] = {}
    for twin, original in rows:
        candidates.setdefault(twin, []).append(original)

    pairs = []
    for twin, originals in candidates.items():
        rule = "adjacent"
        matches = [original for original in originals if is_adjacent_twin(twin, original)]
        if not matches:
            rule = "wide"
            matches = [original for original in originals if is_wide_twin(twin, original)]
        if len(matches) == 1:  # with two possible originals we cannot tell, so do not guess
            twin.canonical_problem_id = matches[0].id
            pairs.append(TwinPair(twin, matches[0], rule))
    return pairs


def is_adjacent_twin(twin: Problem, original: Problem) -> bool:
    ratings_agree = (
        twin.rating is None or original.rating is None or twin.rating == original.rating
    )
    return abs(twin.contest_id - original.contest_id) == 1 and ratings_agree


def is_wide_twin(twin: Problem, original: Problem) -> bool:
    """The caller has already checked that the contests are at most WIDE_TWIN_GAP apart."""
    return twin.rating is not None and twin.rating == original.rating
