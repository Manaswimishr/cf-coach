"""Bringing the recommendations to a server whose database uses the same ids for other things."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from conftest import sign_in
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from test_models import world  # noqa: F401
from test_recommendations import add_user, built, lists_for  # noqa: F401

from app.models import HandleClaim, Problem, RatingChange, Submission, User
from app.services import recommendations as rec
from app.services.cleanup import delete_old_lookups
from app.services.transfer import export_data, import_data, publish_data


def names(items):
    return [item.problem.contest_id for item in items.problems]


@pytest.fixture
def moved(built, tmp_path):  # noqa: F811
    """Export, then replace the database by one of a server that is already in use."""
    engine, zip_file = built, tmp_path / "server_data.zip"
    problems = list(range(1, 60, 2))
    laptop = add_user(engine, "visitor", 1500, problems)
    with Session(engine) as session, session.begin():
        twin = session.scalar(select(Problem).where(Problem.contest_id == 20))
        twin.canonical_problem_id = session.scalar(select(Problem.id).where(Problem.contest_id == 21))
    before = lists_for(engine, laptop)
    with Session(engine) as session:
        export_data(session, rec.DATA_FILE, rec.MODEL_FILE, zip_file)
        exported = {user.id: user.handle for user in session.scalars(select(User))}

    with engine.begin() as connection:
        connection.execute(text("TRUNCATE accounts, users, problems, submissions, rating_changes "
                                "RESTART IDENTITY CASCADE"))  # fmt: skip
    rec.DATA_FILE.unlink()
    rec.MODEL_FILE.unlink()
    with Session(engine) as session, session.begin():
        # Ids 1 to 30 belong to people and problems that the laptop does not know, or knows under
        # other ids.
        for number in range(1, 31):
            session.add(User(handle=f"stranger{number}", source="on_demand", fetch_status="done",
                             fetched_at=datetime.now(UTC)))  # fmt: skip
        session.add(User(handle="USER7", source="on_demand", fetch_status="done", rating=1085,
                         fetched_at=datetime.now(UTC)))  # fmt: skip
        for number in range(30):
            contest = 150 - number if number % 2 else 5000 + number
            rating = None if contest % 15 == 0 else 800 + 100 * (contest % 12)  # as in `world`
            session.add(Problem(contest_id=contest, index="A", name="x", rating=rating, tags=[],
                                in_problemset=True))  # fmt: skip
    with Session(engine) as session, session.begin():
        assert import_data(session, zip_file, rec.DATA_FILE, rec.MODEL_FILE) == 40
    return engine, zip_file, exported, problems, before


def test_nobody_is_mistaken_for_somebody_else(moved):
    engine, _, exported, *_ = moved
    data, _ = rec.load_recommender(Session(engine))
    with Session(engine) as session:
        for exported_id, id_ in zip(range(1, 41), data.user_ids.tolist(), strict=True):
            handle = session.get_one(User, id_).handle
            assert handle.lower() == exported[exported_id]
        strangers = select(User.id).where(User.handle.startswith("stranger"))
        assert not set(session.scalars(strangers)) & set(data.user_ids.tolist())
        # The numbers would have clashed: the laptop used the same ones for sampled users.
        assert set(session.scalars(strangers)) <= set(exported)
        assert session.scalar(select(func.count()).select_from(User)) == 30 + 40


def test_problems_and_twins_are_the_right_ones(moved):
    engine, *_ = moved
    data, _ = rec.load_recommender(Session(engine))
    with Session(engine) as session:
        contests = [session.get_one(Problem, id_).contest_id for id_ in data.problem_ids.tolist()]
        assert contests == list(range(1, 151))
        twin = session.scalar(select(Problem).where(Problem.contest_id == 20))
        assert session.get_one(Problem, twin.canonical_problem_id).contest_id == 21


def test_a_visitor_gets_the_same_recommendations_as_before(moved):
    engine, _, _, problems, before = moved
    with Session(engine) as session:
        ids = dict(session.execute(select(Problem.contest_id, Problem.id)).all())
    visitor = add_user(engine, "visitor", 1500, [ids[contest] for contest in problems])
    after = lists_for(engine, visitor)
    assert len(before.for_you.problems) == 10
    assert names(after.for_you) == names(before.for_you)
    assert [p.solve_chance for p in after.for_you.problems] == [
        p.solve_chance for p in before.for_you.problems
    ]


def test_a_second_import_changes_nothing(moved):
    engine, zip_file, *_ = moved
    first, _ = rec.load_recommender(Session(engine))
    with Session(engine) as session, session.begin():
        import_data(session, zip_file, rec.DATA_FILE, rec.MODEL_FILE)
    second = rec.RecommenderData.load(rec.DATA_FILE)
    assert np.array_equal(first.user_ids, second.user_ids)
    assert np.array_equal(first.problem_ids, second.problem_ids)
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(User)) == 70
        kept = session.scalars(select(User).where(User.handle == "USER7")).one()
        assert (kept.source, kept.fetch_status) == ("on_demand", "done")


def test_on_vercel_the_files_come_from_the_database(moved):
    engine, zip_file, _, problems, before = moved
    rec.DATA_FILE.unlink()
    rec.MODEL_FILE.unlink()
    with Session(engine) as session, pytest.raises(rec.RecommendationsNotBuilt):
        rec.load_recommender(session)
    loaded = []
    for _ in range(2):  # publishing again replaces the row
        with Session(engine) as session, session.begin():
            assert publish_data(session, zip_file) == 40
        with Session(engine) as session:
            loaded.append(rec.load_recommender(session)[0])
            assert rec.load_recommender(session)[0] is loaded[-1]  # kept in memory
    assert loaded[0] is not loaded[1]
    with Session(engine) as session:
        ids = dict(session.execute(select(Problem.contest_id, Problem.id)).all())
    visitor = add_user(engine, "visitor", 1500, [ids[contest] for contest in problems])
    assert names(lists_for(engine, visitor).for_you) == names(before.for_you)


def test_files_of_another_database_are_not_exported(moved, tmp_path):
    engine, zip_file, *_ = moved
    with Session(engine) as session, session.begin():
        session.execute(text("DELETE FROM users WHERE handle = 'user8'"))
    with Session(engine) as session, pytest.raises(ValueError, match="another database"):
        export_data(session, rec.DATA_FILE, rec.MODEL_FILE, tmp_path / "x.zip")


def test_clean_up_keeps_owners_and_the_sample(engine):
    now = datetime.now(UTC)
    old, new = now - timedelta(days=31), now - timedelta(days=29)
    with Session(engine) as session, session.begin():
        problem = Problem(contest_id=1, index="A", name="A", tags=[], in_problemset=True)
        session.add(problem)
        for number, (handle, source, fetched_at) in enumerate(
            [("old", "on_demand", old), ("new", "on_demand", new), ("sampled", "sampled", old),
             ("owner", "on_demand", old)]
        ):  # fmt: skip
            user = User(handle=handle, source=source, fetch_status="done", fetched_at=fetched_at)
            session.add(user)
            session.flush()
            session.add(Submission(id=number, user_id=user.id, problem_id=problem.id,
                                   created_at=old, language="C++", passed_test_count=0, time_ms=0, memory_bytes=0,
                                   participant_type="PRACTICE"))  # fmt: skip
            session.add(RatingChange(user_id=user.id, contest_id=1, updated_at=old, old_rating=0,
                                     new_rating=1))  # fmt: skip
    from app.main import app

    sign_in(engine, TestClient(app), "owner")
    with Session(engine) as session, session.begin():
        assert delete_old_lookups(session, now) == 1
    with Session(engine) as session:
        assert set(session.scalars(select(User.handle))) == {"new", "sampled", "owner"}
        assert session.scalar(select(func.count()).select_from(Submission)) == 3
        assert session.scalar(select(func.count()).select_from(HandleClaim)) == 1
