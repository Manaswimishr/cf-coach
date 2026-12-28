from sqlalchemy import select
from sqlalchemy.orm import Session

from app.codeforces.schemas import ApiProblemset
from app.models import Problem
from app.services.problems import link_twins, save_problemset


def add(session, contest_id, index, name, rating, listed):
    problem = Problem(
        contest_id=contest_id, index=index, name=name, rating=rating, tags=[], in_problemset=listed
    )
    session.add(problem)
    session.flush()
    return problem


def test_save_problemset_handles_missing_fields_and_updates_existing_rows(engine):
    def problemset(rating, solved):
        return ApiProblemset.model_validate(
            {
                "problems": [
                    {"contestId": 1, "index": "A", "name": "One", "rating": rating, "tags": ["dp"]},
                    {"contestId": 2, "index": "B", "name": "Two"},
                    {"index": "C", "name": "No contest", "tags": []},
                ],
                "problemStatistics": [{"contestId": 1, "index": "A", "solvedCount": solved}],
            }
        )

    with Session(engine) as session:
        assert save_problemset(session, problemset(800, 10)) == 2
        assert save_problemset(session, problemset(900, 11)) == 2
        one, two = session.scalars(select(Problem).order_by(Problem.contest_id))
        assert (one.rating, one.tags, one.solved_count) == (900, ["dp"], 11)
        assert (two.rating, two.tags, two.solved_count) == (None, [], None)


def test_link_twins(engine):
    with Session(engine) as session:
        original = add(session, 444, "C", "DZY Loves Colors", 2400, listed=True)
        twin = add(session, 445, "E", "DZY Loves Colors", 2400, listed=False)

        # Real example of the same name for different problems. Both are listed.
        add(session, 515, "B", "Drazil and His Happy Friends", 1300, listed=True)
        add(session, 516, "E", "Drazil and His Happy Friends", 3100, listed=True)
        # Same name, but not a contest next to it
        add(session, 100, "A", "Sum", 1000, listed=True)
        add(session, 200, "A", "Sum", 1000, listed=False)
        # Same name next to it, but the ratings disagree
        add(session, 300, "A", "Game", 1000, listed=True)
        add(session, 301, "A", "Game", 2000, listed=False)
        # Two possible originals
        add(session, 400, "A", "Tree", 1000, listed=True)
        add(session, 401, "A", "Tree", 1000, listed=False)
        add(session, 402, "A", "Tree", 1000, listed=True)

        assert link_twins(session) == [(twin, original)]
        assert link_twins(session) == [(twin, original)]  # running it again changes nothing
        assert twin.canonical_problem_id == original.id
        assert original.canonical_problem_id is None
