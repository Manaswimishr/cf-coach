from datetime import UTC, datetime, timedelta

from link_twins import update_twins
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.codeforces.schemas import ApiProblemset
from app.models import Problem
from app.services.problems import link_twins, problemset_is_old, save_problemset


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


def test_problem_list_is_old_when_missing_or_after_a_day(engine):
    with Session(engine) as session:
        assert problemset_is_old(session)
        problem = add(session, 1, "A", "One", 800, listed=True)
        assert problemset_is_old(session)  # saved before the updated_at column existed
        problem.updated_at = datetime.now(UTC) - timedelta(hours=23)
        assert not problemset_is_old(session)
        problem.updated_at = datetime.now(UTC) - timedelta(hours=25)
        assert problemset_is_old(session)


def linked(session):
    """Run link_twins and return pairs like ("445E", "444C", "adjacent")."""
    return [
        (
            f"{p.twin.contest_id}{p.twin.index}",
            f"{p.original.contest_id}{p.original.index}",
            p.rule,
        )
        for p in link_twins(session)
    ]


def test_adjacent_twins(engine):
    with Session(engine) as session:
        original = add(session, 444, "C", "DZY Loves Colors", 2400, listed=True)
        twin = add(session, 445, "E", "DZY Loves Colors", 2400, listed=False)
        # A missing rating is not a conflict
        add(session, 500, "A", "New", 900, listed=True)
        add(session, 501, "A", "New", None, listed=False)
        # Real example of one name for two different problems. Both are listed.
        add(session, 515, "B", "Drazil and His Happy Friends", 1300, listed=True)
        add(session, 516, "E", "Drazil and His Happy Friends", 3100, listed=True)
        # The ratings disagree
        add(session, 300, "A", "Game", 1000, listed=True)
        add(session, 301, "A", "Game", 2000, listed=False)
        # Two possible originals
        add(session, 400, "A", "Tree", 1000, listed=True)
        add(session, 401, "A", "Tree", 1000, listed=False)
        add(session, 402, "A", "Tree", 1000, listed=True)

        expected = [("445E", "444C", "adjacent"), ("501A", "500A", "adjacent")]
        assert linked(session) == expected
        assert linked(session) == expected  # running it again changes nothing
        assert twin.canonical_problem_id == original.id
        assert original.canonical_problem_id is None


def test_wide_twins(engine):
    with Session(engine) as session:
        # Real example, 20 apart
        add(session, 1210, "C", "Kamil and Making a Stream", 2000, listed=True)
        add(session, 1230, "E", "Kamil and Making a Stream", 2000, listed=False)
        # 40 apart is allowed, 41 is not
        add(session, 100, "A", "Forty", 1000, listed=True)
        add(session, 140, "A", "Forty", 1000, listed=False)
        add(session, 200, "A", "Forty-one", 1000, listed=True)
        add(session, 241, "A", "Forty-one", 1000, listed=False)
        # Both ratings must be known and equal
        add(session, 300, "A", "Unknown", 1000, listed=True)
        add(session, 310, "A", "Unknown", None, listed=False)
        add(session, 320, "A", "Different", 1000, listed=True)
        add(session, 330, "A", "Different", 1100, listed=False)
        # Two possible originals
        add(session, 400, "A", "Tree", 1000, listed=True)
        add(session, 410, "A", "Tree", 1000, listed=False)
        add(session, 420, "A", "Tree", 1000, listed=True)
        # An adjacent match wins over a wide one
        add(session, 500, "A", "Sum", 1000, listed=True)
        add(session, 501, "A", "Sum", 1000, listed=False)
        add(session, 520, "A", "Sum", 1000, listed=True)

        assert linked(session) == [
            ("140A", "100A", "wide"),
            ("501A", "500A", "adjacent"),
            ("1230E", "1210C", "wide"),
        ]


def test_script_writes_adjacent_and_wide_pairs_to_separate_files(engine, tmp_path):
    with Session(engine) as session, session.begin():
        add(session, 444, "C", "DZY Loves Colors", 2400, listed=True)
        add(session, 445, "E", "DZY Loves Colors", 2400, listed=False)
        add(session, 1210, "C", "Kamil and Making a Stream", 2000, listed=True)
        add(session, 1230, "E", "Kamil and Making a Stream", 2000, listed=False)
    update_twins(engine, tmp_path)

    adjacent = (tmp_path / "twin_pairs.csv").read_text(encoding="utf-8-sig").splitlines()
    wide = (tmp_path / "twin_pairs_wide.csv").read_text(encoding="utf-8-sig").splitlines()
    assert len(adjacent) == len(wide) == 2  # a header and one pair each
    assert "445E" in adjacent[1]
    assert "1230E,2000,1210C,2000,20" in wide[1]
    with Session(engine) as session:  # the links were saved too
        assert len([p for p in session.scalars(select(Problem)) if p.canonical_problem_id]) == 2
