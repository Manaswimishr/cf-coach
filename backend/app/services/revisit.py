"""The revisit list: problems worth another try, with growing pauses (spaced repetition).

Nothing is stored here. The schedule is worked out again each time from the submissions and from the
clicks on "Done", which the browser remembers until Phase 5.5.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Problem
from app.services.profile import load_attempts
from app.services.topics import NOT_AN_ATTEMPT

PAUSES = [timedelta(days=3), timedelta(days=7), timedelta(days=21)]
MIN_FAILED = 3  # failed attempts before the first solve
# Attempts this close together are one sitting, not a new review.
SAME_SITTING = timedelta(days=1)

FAILED, SOLVED, DONE = "failed", "solved", "done"


@dataclass
class RevisitItem:
    problem: Problem
    solved: bool
    failed_attempts: int  # before the first solve
    last_attempt_at: datetime
    due_at: datetime


def due_date(events: Iterable[tuple[datetime, str]]) -> datetime | None:
    """When to try this problem again. None if it is not on the list.

    - A problem joins the list with its first failed attempt.
    - If it is solved within a day of that, it stays only after 3 or more failed attempts.
    - Solving it later is a review, like clicking "Done": the next pause is longer.
    - A new failed attempt starts again with the shortest pause.
    - After three reviews the problem leaves the list.

    One solve never counts twice: a click counts only when the problem is due, and a solve counts
    only if at least a day has passed since the last attempt or review.
    """
    listed = finished = solved = False
    failed = reviews = 0
    first_failed = last = None
    for time, kind in sorted(events):
        if kind == FAILED:
            if not solved:
                failed += 1
                first_failed = first_failed or time
            if not solved or listed or finished:
                listed, finished, reviews, last = True, False, 0, time
        elif kind == SOLVED:
            first_solve, solved = not solved, True
            if not listed:
                continue
            if time - last >= SAME_SITTING:
                reviews += 1
            elif first_solve and time - first_failed < SAME_SITTING and failed < MIN_FAILED:
                listed = False  # solved quickly: no need to come back
            last = time
        elif listed and time >= last + PAUSES[reviews]:  # DONE
            reviews += 1
            last = time
        if listed and reviews == len(PAUSES):
            listed, finished = False, True
    return last + PAUSES[reviews] if listed else None


def problem_key(problem: Problem) -> str:
    """How the browser remembers a problem. Our own ids could change with a new database."""
    return f"{problem.contest_id}-{problem.index}"


def find_revisits(
    session: Session, user_id: int, done: dict[str, list[datetime]]
) -> list[RevisitItem]:
    """All problems on the list, the most recently attempted first."""
    attempts = defaultdict(list)
    for attempt in load_attempts(session, user_id):  # twins already count as the original
        if attempt.verdict not in NOT_AN_ATTEMPT:
            attempts[attempt.problem_id].append(attempt)
    # A problem solved with the first attempt can never be on the list.
    interesting = [id_ for id_, tries in attempts.items() if tries[0].verdict != "OK"]
    problems = session.scalars(
        select(Problem).where(Problem.id.in_(interesting), Problem.in_problemset)
    )
    items = []
    for problem in problems:
        tries = attempts[problem.id]
        events = [(a.created_at, SOLVED if a.verdict == "OK" else FAILED) for a in tries]
        events += [(time, DONE) for time in done.get(problem_key(problem), [])]
        due_at = due_date(events)
        if due_at is None:
            continue
        verdicts = [a.verdict for a in tries]
        solved = "OK" in verdicts
        items.append(
            RevisitItem(
                problem=problem,
                solved=solved,
                failed_attempts=verdicts.index("OK") if solved else len(verdicts),
                last_attempt_at=tries[-1].created_at,
                due_at=due_at,
            )
        )
    return sorted(items, key=lambda item: item.last_attempt_at, reverse=True)
