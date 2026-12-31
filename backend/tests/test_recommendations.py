"""The app must recommend exactly what the frozen method of Phase 4 recommends."""

from datetime import UTC, datetime, timedelta

import build_recommender
import final_test
import numpy as np
import pytest
import ranking
from fastapi.testclient import TestClient
from sqlalchemy import insert, select, update
from sqlalchemy.orm import Session
from conftest import sign_in
from test_models import C1, C2, load, submission, world  # noqa: F401

from app.api.profile import get_client
from app.db import get_engine, get_session
from app.main import app
from app.models import Problem, SavedRecommendation, Submission, User
from app.services import recommendations as rec
from app.services.bulk import insert_rows
from app.services.solve_features import solve_features
from periods import VALIDATION_START


@pytest.fixture
def built(world, tmp_path, monkeypatch):  # noqa: F811
    """The world as it was at the start of validation, with the files for the app."""
    with Session(world) as session, session.begin():
        session.query(Submission).filter(Submission.created_at >= VALIDATION_START).delete()
        session.execute(update(User).values(fetched_at=VALIDATION_START + timedelta(hours=5)))
        for user in session.scalars(select(User)):
            user.rating = None if user.id == 40 else 900 + 15 * user.id + 80
    monkeypatch.setattr(rec, "DATA_FILE", tmp_path / "recommender.npz")
    monkeypatch.setattr(rec, "MODEL_FILE", tmp_path / "solve_model.json")
    monkeypatch.setattr(rec, "_loaded", None)
    monkeypatch.setattr(build_recommender, "get_engine", lambda: world)
    build_recommender.main()
    return world


def lists_for(engine, user_id, now=VALIDATION_START):
    with Session(engine) as session:
        data, model = rec.load_recommender(session)
        return rec.recommend_for(session, data, model, session.get_one(User, user_id), now)


def ids(items):
    return [item.problem.id for item in items.problems]


def add_user(engine, handle, rating, problem_ids, source="on_demand", first_id=90_000):
    with Session(engine) as session, session.begin():
        user = User(handle=handle, rating=rating, source=source, fetch_status="done",
                    fetched_at=datetime.now(UTC))  # fmt: skip
        session.add(user)
        session.flush()
        when = VALIDATION_START - timedelta(days=20)
        rows = [
            submission(first_id + i, user.id, p, when, "OK", rating)
            for i, p in enumerate(problem_ids)
        ]
        insert_rows(session, insert(Submission), rows)
        return user.id


def test_settings_are_the_frozen_ones():
    assert rec.FOR_YOU_RANGE == final_test.SIMILAR_RANGE
    assert rec.NEIGHBORS == final_test.SIMILAR_NEIGHBORS
    assert rec.NEIGHBOR_DAYS == final_test.SIMILAR_WINDOW
    assert rec.POPULAR_RANGE == final_test.POPULAR_RANGE


@pytest.mark.parametrize("neighbors", [50, 5])
def test_for_you_is_exactly_the_frozen_method(built, monkeypatch, neighbors):
    monkeypatch.setattr(rec, "NEIGHBORS", neighbors)  # 5: also when many users are left out
    history = load(built)
    candidates, popularity = ranking.find_candidates(history, C1)
    users = np.arange(39)
    rating = np.array([900.0 + 15 * (u + 1) + 80 for u in users])
    before = ranking.pair_table(history, history.tried_at < C1)[:, candidates].toarray()
    snapshot = ranking.Snapshot(
        cutoff=C1, problem=candidates, popularity=popularity, user=users, rating=rating,
        attempted=before[users], tried=before[users], focus=before[users],
        difference=history.problem_rating[candidates] - rating[:, None].astype(np.float32),
    )  # fmt: skip
    scores = ranking.similar_user_scores(history, snapshot, neighbors, final_test.SIMILAR_WINDOW)
    allowed = ranking.allowed_table(snapshot, final_test.SIMILAR_RANGE)
    for u in users:
        expected = ranking.top_columns(scores[u], allowed[u], 10)
        found = ids(lists_for(built, int(history.user_ids[u])).for_you)
        assert found == history.problem_ids[candidates[expected]].tolist()
        assert found


def test_lists_have_new_problems_in_their_range_and_never_share_one(built):
    with Session(built) as session:
        tried = set(session.scalars(select(Submission.problem_id).where(
            Submission.user_id == 5, Submission.verdict.not_in(["COMPILATION_ERROR"]))))  # fmt: skip
    result = lists_for(built, 5)
    rating = 900 + 75 + 80
    for items, low, high in [
        (result.for_you, -100, 200), (result.focus_areas, -100, 200), (result.stretch, 100, 300),
    ]:  # fmt: skip
        assert len(items.problems) <= 10
        assert all(rating + low <= item.problem.rating <= rating + high for item in items.problems)
    everything = ids(result.for_you) + ids(result.focus_areas) + ids(result.stretch)
    assert len(everything) == len(set(everything))
    assert not tried & set(everything)


def test_every_focus_area_problem_has_a_focus_tag(built):
    found = 0
    for user_id in range(1, 12):
        with Session(built) as session:
            tags, _ = rec.find_focus_tags(session, session.get_one(User, user_id))
        for item in lists_for(built, user_id).focus_areas.problems:
            found += 1
            assert set(tags) & set(item.problem.tags)
            assert "Focus area: " in item.reason
    assert found


def test_ranges_follow_the_rating(built):
    before = lists_for(built, 5)
    with Session(built) as session, session.begin():
        session.get_one(User, 5).rating = 1500
    after = lists_for(built, 5)
    assert max(i.problem.rating for i in before.for_you.problems) < 1300
    assert min(i.problem.rating for i in after.for_you.problems) >= 1400


def test_twins_of_attempted_problems_are_not_recommended(built):
    user_id = add_user(built, "visitor", 1100, range(1, 13))
    target = ids(lists_for(built, user_id).for_you)[0]
    with Session(built) as session, session.begin():
        twin = Problem(contest_id=9999, index="A", name="twin", rating=None, tags=[],
                       in_problemset=False, canonical_problem_id=target)  # fmt: skip
        session.add(twin)
        session.flush()
        session.add(Submission(**submission(95_000, user_id, twin.id, VALIDATION_START - timedelta(1))))
    assert target not in ids(lists_for(built, user_id).for_you)


# Users outside the sample


def test_a_looked_up_user_gets_similar_users_but_never_joins_them(built):
    files = [rec.DATA_FILE, rec.MODEL_FILE]
    before = lists_for(built, 5)
    old_data = rec.load_recommender(Session(built))[0]
    user_id = add_user(built, "visitor", 1100, range(1, 31))
    result = lists_for(built, user_id)
    assert result.note is None
    assert any("users most similar to you" in item.reason for item in result.for_you.problems)

    model = files[1].read_bytes()
    build_recommender.main()
    new_data = rec.load_recommender(Session(built))[0]
    assert user_id not in new_data.user_ids
    assert (new_data.tried != old_data.tried).nnz == 0
    assert (new_data.recent != old_data.recent).nnz == 0
    np.testing.assert_array_equal(new_data.popularity, old_data.popularity)
    assert files[1].read_bytes() == model  # the same solve model
    assert ids(lists_for(built, 5).for_you) == ids(before.for_you)


def test_few_problems_fall_back_to_popular_in_range(built):
    user_id = add_user(built, "beginner", 1100, range(1, 6))
    result = lists_for(built, user_id)
    assert "fewer than 10" in result.note
    assert all(1100 <= item.problem.rating <= 1300 for item in result.for_you.problems)
    assert result.for_you.problems[0].reason == "Popular at this level."


def test_unrated_users_get_easy_problems(built):
    user_id = add_user(built, "new", None, [])
    result = lists_for(built, user_id)
    assert "no rating yet" in result.note
    assert result.for_you.problems
    assert all(800 <= item.problem.rating <= 1000 for item in result.for_you.problems)
    assert "first rated contest" in result.focus_areas.message
    assert "first rated contest" in result.stretch.message


# Empty focus areas say why


def test_messages_when_there_are_no_focus_topics(built):
    few = add_user(built, "few", 1100, range(1, 4))
    assert "No topic has 5" in lists_for(built, few).focus_areas.message
    with Session(built) as session:
        equal = session.scalars(select(Problem.id).where(Problem.rating == 1100)).all()
    # Everything solved at the same rating: every topic is exactly average.
    average = add_user(built, "average", 1100, equal, first_id=91_000)
    with Session(built) as session, session.begin():
        session.execute(update(Problem).where(Problem.id.in_(equal)).values(tags=["dp"]))
    result = lists_for(built, average).focus_areas
    assert result.problems == []
    assert "below your own average" in result.message


def test_message_when_no_unshown_problem_matches(built, monkeypatch):
    monkeypatch.setattr(rec, "find_focus_tags", lambda session, user: (["games"], None))
    with Session(built) as session, session.begin():
        session.add(Problem(contest_id=8888, index="A", name="new", rating=1100, tags=["games"],
                            in_problemset=True))  # fmt: skip
    result = lists_for(built, 5).focus_areas
    assert result.problems == []
    assert "already tried" in result.message and "games" in result.message


# Solve chance


def test_solve_chance_never_changes_the_lists(built, monkeypatch):
    with_labels = lists_for(built, 5)
    monkeypatch.setattr(rec, "SHOW_SOLVE_CHANCE", False)
    without = lists_for(built, 5)
    for name in ["for_you", "focus_areas", "stretch"]:
        assert ids(getattr(with_labels, name)) == ids(getattr(without, name))
    words = {"Very likely", "Likely", "Uncertain"}
    assert with_labels.for_you.problems
    assert {item.solve_chance for item in with_labels.for_you.problems} <= words


def test_unrated_users_get_no_solve_chance(built):
    problems = lists_for(built, 40).for_you.problems  # user 40 has no rating
    assert problems
    assert all(item.solve_chance is None for item in problems)


def test_the_app_describes_a_problem_like_the_training_did(built):
    """The model must get the same features in the app as in training."""
    seen = []

    class Model:
        def predict(self, features):
            seen.append(features)
            return np.ones(len(features))

    with Session(built) as session:
        data, _ = rec.load_recommender(session)
        user = session.get_one(User, 5)
        result = rec.recommend_for(session, data, Model(), user, VALIDATION_START)
    history = load(built)
    shown = ids(result.for_you) + ids(result.focus_areas) + ids(result.stretch)
    count = len(shown)
    expected = solve_features(
        history, np.full(count, np.searchsorted(history.user_ids, 5)),
        np.searchsorted(history.problem_ids, shown), np.full(count, C1), np.full(count, user.rating),
    )  # fmt: skip
    np.testing.assert_array_equal(seen[0], expected)


@pytest.mark.parametrize(
    ("chance", "words"),
    [(1, "Very likely"), (0.85, "Very likely"), (0.84, "Likely"), (0.7, "Likely"),
     (0.69, "Uncertain"), (0.49, "Uncertain"), (0, "Uncertain")],
)  # fmt: skip
def test_chance_in_words(chance, words):
    assert rec.chance_in_words(chance) == words


# Endpoints


class NoCodeforces:
    """A new user without any submissions. Known users are fresh, so nobody else is asked for."""

    def get_submissions(self, handle):
        return []

    get_rating_changes = get_submissions

    def get_problemset(self):
        raise AssertionError("not needed")


@pytest.fixture
def api(built, monkeypatch):
    def session_for_test():
        with Session(built) as session:
            yield session

    with Session(built) as session, session.begin():
        session.execute(update(User).values(fetched_at=datetime.now(UTC)))
        session.execute(update(Problem).values(updated_at=datetime.now(UTC)))
    app.dependency_overrides = {
        get_engine: lambda: built, get_session: session_for_test, get_client: NoCodeforces,
    }  # fmt: skip
    client = TestClient(app)
    client.engine = built
    yield client
    app.dependency_overrides = {}


def test_recommendations_endpoint(api):
    sign_in(api.engine, api, "user5")
    body = api.get("/users/user5/recommendations").json()
    assert body["data_until"] == "2026-11-02"
    first = body["for_you"]["problems"][0]
    contest_id, index = first["problem"]["key"].split("-")
    assert first["problem"]["url"] == f"https://codeforces.com/problemset/problem/{contest_id}/{index}"
    assert "*special" not in first["problem"]["tags"]


def test_a_new_user_without_submissions_gets_a_starter_list(api):
    assert api.get("/users/newcomer/summary").json()["code"] == "no_submissions"
    sign_in(api.engine, api, "newcomer")
    body = api.get("/users/newcomer/recommendations").json()
    assert len(body["for_you"]["problems"]) == 10
    assert api.get("/users/newcomer/revisit").json()["due"] == []


def test_missing_files_give_a_clear_answer(api, monkeypatch, tmp_path):
    monkeypatch.setattr(rec, "DATA_FILE", tmp_path / "nothing.npz")
    sign_in(api.engine, api, "user5")
    response = api.get("/users/user5/recommendations")
    assert response.status_code == 503
    assert response.json()["code"] == "recommendations_not_built"
    assert "README" in response.json()["message"]


def test_files_of_another_database_are_noticed(api, built):
    with Session(built) as session, session.begin():
        data = rec.load_recommender(session)[0]
        data.candidate_ids = data.candidate_ids + 100_000
    sign_in(api.engine, api, "user5")
    assert api.get("/users/user5/recommendations").json()["code"] == "recommendations_not_built"


def test_revisit_endpoint(api, built):
    now = datetime.now(UTC)
    user_id = add_user(built, "learner", 1100, [])
    rows = [
        (1, 10, "WRONG_ANSWER"), (2, 5, "WRONG_ANSWER"), (3, 1, "WRONG_ANSWER"),
        (4, 9, "WRONG_ANSWER"), (4, 9, "OK"),  # solved quickly, so not on the list
        (6, 8, "COMPILATION_ERROR"), (20, 8, "WRONG_ANSWER"),  # no attempt, unlisted problem
    ]  # fmt: skip
    with Session(built) as session, session.begin():
        insert_rows(session, insert(Submission), [
            submission(97_000 + i, user_id, p, now - timedelta(days=days), verdict)
            for i, (p, days, verdict) in enumerate(rows)
        ])  # fmt: skip

    def ask():
        response = api.get("/users/learner/revisit")
        assert response.status_code == 200
        return response.json()

    def keys(items):
        return [item["problem"]["key"] for item in items]

    sign_in(built, api, "learner")
    body = ask()
    assert keys(body["due"]) == ["2-A", "1-A"]  # the most recent attempt first
    assert (body["due_count"], body["later_count"]) == (2, 1)
    assert body["due"][0]["failed_attempts"] == 1 and not body["due"][0]["solved"]

    assert api.post("/users/learner/revisit/2-A/done").status_code == 204
    assert api.put("/users/learner/revisit/1-A/skip").status_code == 204
    assert api.put("/users/learner/revisit/1-A/skip").status_code == 204  # twice is harmless
    body = ask()
    assert body["due"] == []
    assert body["later_count"] == 2
    assert keys(body["skipped"]) == ["1-A"]

    assert api.delete("/users/learner/revisit/1-A/skip").status_code == 204
    assert keys(ask()["due"]) == ["1-A"]
    for key in ["9999-Z", "x-A", "99999999999-A", "A"]:
        assert api.post(f"/users/learner/revisit/{key}/done").json()["code"] == "problem_not_found"


def test_import_of_the_clicks_that_a_browser_remembered(api, built):
    now = datetime.now(UTC)
    user_id = add_user(built, "learner", 1100, [])
    with Session(built) as session, session.begin():
        insert_rows(session, insert(Submission), [
            submission(97_000 + p, user_id, p, now - timedelta(days=20), "WRONG_ANSWER")
            for p in (1, 2, 3)
        ])  # fmt: skip
    sign_in(built, api, "learner")
    clicks = {
        "done": {"1-A": [now.isoformat()], "3-A": ["2099-01-01T00:00:00Z"], "9999-Z": []},
        "skipped": ["2-A", "nonsense"],
    }
    for _ in range(2):  # importing twice changes nothing
        assert api.post("/users/learner/revisit/import", json=clicks).status_code == 204
        body = api.get("/users/learner/revisit").json()
        assert [item["problem"]["key"] for item in body["due"]] == ["3-A"]  # not in the future
        assert (body["later_count"], len(body["skipped"])) == (1, 1)
    no_zone = {"done": {"1-A": ["2026-01-01T00:00:00"]}}
    assert api.post("/users/learner/revisit/import", json=no_zone).status_code == 422


def test_the_first_lists_of_each_day_are_saved(api, built):
    sign_in(built, api, "user5")
    path = "/users/user5/recommendations"
    first = api.get(path).json()
    assert api.get(f"{path}/earlier").json() == []  # today is not earlier
    with Session(built) as session, session.begin():
        session.get_one(User, 5).rating = 1500  # other lists later on the same day
    assert api.get(path).json() != first
    with Session(built) as session, session.begin():
        session.execute(
            update(SavedRecommendation).values(shown_on=SavedRecommendation.shown_on - 1)
        )
    earlier = api.get(f"{path}/earlier").json()
    for tab in ("for_you", "focus_areas", "stretch"):
        shown = [item["problem"] for item in first[tab]["problems"]]
        assert [item["problem"] for item in earlier if item["tab"] == tab] == shown
