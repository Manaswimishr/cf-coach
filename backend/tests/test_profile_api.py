import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.access import require_owner
from app.api.profile import get_client
from app.codeforces.client import CodeforcesUnavailable, HandleNotFound
from app.codeforces.schemas import ApiProblemset, ApiRatingChange, ApiSubmission
from app.db import get_engine, get_session
from app.main import app
from app.models import Problem, Submission, User
from app.services.user_history import save_user_history


class FakeClient:
    """Answers with the saved responses and remembers what was asked."""

    def __init__(self, submissions, rating_changes):
        self.submissions = TypeAdapter(list[ApiSubmission]).validate_python(submissions)
        self.rating_changes = TypeAdapter(list[ApiRatingChange]).validate_python(rating_changes)
        self.error = None
        self.calls = []

    def get_submissions(self, handle):
        self.calls.append(handle)
        time.sleep(0.05)  # gives simultaneous requests a chance to overlap
        if self.error:
            raise self.error
        return self.submissions

    def get_rating_changes(self, handle):
        return self.rating_changes

    def get_problemset(self):
        self.calls.append("problemset")
        problem = {"contestId": 444, "index": "C", "name": "DZY Loves Colors", "rating": 2400,
                   "tags": ["data structures"]}  # fmt: skip
        return ApiProblemset.model_validate({"problems": [problem], "problemStatistics": []})


@pytest.fixture
def codeforces(load_fixture):
    return FakeClient(
        load_fixture("user_status.json")["result"], load_fixture("user_rating.json")["result"]
    )


@pytest.fixture
def api(engine, codeforces):
    def session_for_test():
        with Session(engine) as session:
            yield session

    app.dependency_overrides = {
        get_engine: lambda: engine,
        get_session: session_for_test,
        get_client: lambda: codeforces,
        # These tests check numbers. test_access.py checks who may see them.
        require_owner: lambda: None,
    }
    yield TestClient(app)
    app.dependency_overrides = {}


def change_user(engine, **values):
    with Session(engine) as session, session.begin():
        user = session.scalar(select(User))
        for name, value in values.items():
            setattr(user, name, value)


def test_new_user_is_fetched_stored_and_flagged(api, engine, codeforces):
    response = api.get("/users/TOURIST/summary")
    assert response.status_code == 200
    body = response.json()
    assert body["handle"] == "tourist"  # official spelling
    assert (body["rating"], body["max_rating"], body["contests"]) == (3408, 3408, 5)
    # 7 solo submissions on 7 problems. The compilation error is not an attempt, and
    # one wrong answer and one runtime error are not solved.
    assert body["solved"] == 4
    details = api.get("/users/tourist/details").json()
    assert (details["submissions"], details["attempted"]) == (7, 6)
    assert details["average_solved_rating"] == 2267  # 2400, 2000 and 2400; one is unrated
    with Session(engine) as session:
        assert session.scalar(select(User.source)) == "on_demand"


def test_fresh_user_is_not_fetched_again_but_an_old_one_is(api, engine, codeforces):
    for path in ("summary", "topics", "rating-history"):
        assert api.get(f"/users/tourist/{path}").status_code == 200
    assert codeforces.calls == ["tourist", "problemset"]

    change_user(engine, fetched_at=datetime.now(UTC) - timedelta(hours=25))
    assert api.get("/users/tourist/summary").status_code == 200
    assert codeforces.calls == ["tourist", "problemset", "tourist"]  # the problem list is fresh
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Submission)) == 7


def test_simultaneous_requests_fetch_only_once(api, codeforces):
    paths = ["summary", "topics", "rating-history"]
    with ThreadPoolExecutor(3) as pool:
        responses = list(pool.map(lambda path: api.get(f"/users/tourist/{path}"), paths))
    assert [r.status_code for r in responses] == [200, 200, 200]
    assert codeforces.calls.count("tourist") == 1


def test_looking_up_a_sampled_user_keeps_them_sampled(api, engine):
    with Session(engine) as session, session.begin():
        session.add(User(handle="tourist", source="sampled", band="2600+", sample_order=1))
    assert api.get("/users/tourist/summary").status_code == 200
    with Session(engine) as session:
        user = session.scalar(select(User))
        assert (user.source, user.band, user.fetch_status) == ("sampled", "2600+", "done")


def test_renamed_user_is_recognised_by_their_submissions(api, engine):
    api.get("/users/tourist/summary")
    change_user(engine, handle="old_name", source="sampled")
    assert api.get("/users/tourist/summary").status_code == 200
    with Session(engine) as session:
        assert session.execute(select(User.handle, User.source)).all() == [("tourist", "sampled")]


def test_collecting_a_user_who_was_looked_up_under_a_new_name(api, engine, codeforces):
    api.get("/users/tourist/summary")
    with Session(engine) as session, session.begin():
        sampled = User(handle="old_name", source="sampled")
        session.add(sampled)
        session.flush()
        save_user_history(session, sampled, codeforces.submissions, codeforces.rating_changes)
    with Session(engine) as session:
        assert session.scalars(select(User.handle)).all() == ["old_name"]
        assert session.scalar(select(func.count()).select_from(Submission)) == 7


def test_twins_use_the_original_problem(api, engine):
    topics = {t["tag"]: t for t in api.get("/users/tourist/topics").json()}
    with Session(engine) as session:
        twin = session.scalar(select(Problem).where(Problem.contest_id == 445))
        assert twin.canonical_problem_id is not None
    assert topics["data structures"]["solved"] >= 1
    assert "*special" not in topics


def test_rating_history_is_in_time_order(api):
    points = api.get("/users/tourist/rating-history").json()
    assert [p["new_rating"] for p in points] == [1602, 1764, 1878, 3382, 3408]


def test_activity_uses_the_local_dates_of_the_viewer(api, engine, codeforces):
    # 20:00 UTC yesterday is already today in India (UTC+5:30), but still yesterday in New York.
    now = datetime.now(UTC)
    late = (now - timedelta(days=1)).replace(hour=20, minute=0, second=0, microsecond=0)
    codeforces.submissions = codeforces.submissions[-1:]
    codeforces.submissions[0].creation_time_seconds = int(late.timestamp())

    def day_in(timezone):
        body = api.get("/users/tourist/activity", params={"timezone": timezone}).json()
        [day] = body["days"]
        assert day["submissions"] == body["longest_streak"] == 1
        return day["day"]

    assert day_in("Asia/Kolkata") == now.date().isoformat()
    assert day_in("Asia/Calcutta") == now.date().isoformat()  # the old name, sent by Chrome
    assert day_in("America/New_York") == late.date().isoformat()


def test_activity_covers_the_last_year_but_the_longest_streak_covers_everything(api):
    body = api.get("/users/tourist/activity").json()
    assert body["longest_streak"] >= 1
    assert all(day["day"] >= body["first_day"] for day in body["days"])


@pytest.mark.parametrize("timezone", ["Nope/Zone", "../secret", "Asia", ""])
def test_bad_time_zone_is_rejected(api, codeforces, timezone):
    response = api.get("/users/tourist/activity", params={"timezone": timezone})
    assert response.status_code == 422


def test_breakdown_agrees_with_the_summary(api):
    body = api.get("/users/tourist/breakdown").json()
    summary = api.get("/users/tourist/summary").json()
    assert body["solved_by_rating"] == [
        {"rating": 2000, "solved": 1},
        {"rating": 2400, "solved": 2},
    ]
    assert body["solved_unrated"] == 1
    assert summary["solved"] == 4
    verdicts = {v["verdict"]: v["submissions"] for v in api.get("/users/tourist/details").json()["verdicts"]}
    assert verdicts == {"OK": 4, "WRONG_ANSWER": 1, "RUNTIME_ERROR": 1, "COMPILATION_ERROR": 1}


def test_a_problem_solved_in_both_twin_contests_counts_once(api, codeforces):
    # Add an accepted solution of 444C, the original of 445E, which is already solved.
    twin = next(s for s in codeforces.submissions if s.problem.contest_id == 445)
    original = twin.model_copy(deep=True)
    original.id = 1
    original.problem.contest_id, original.problem.index = 444, "C"
    codeforces.submissions.append(original)
    body = api.get("/users/tourist/breakdown").json()
    assert {"rating": 2400, "solved": 2} in body["solved_by_rating"]  # still 2
    details = api.get("/users/tourist/details").json()
    assert details["verdicts"][0] == {"verdict": "OK", "submissions": 5}  # one more submission


PATHS = ["summary", "details", "topics", "rating-history", "activity", "breakdown"]


@pytest.mark.parametrize("path", PATHS)
def test_errors_are_clear(api, engine, codeforces, path):
    codeforces.error = HandleNotFound("handle: User with handle nobody not found")
    response = api.get(f"/users/nobody/{path}")
    assert (response.status_code, response.json()["code"]) == (404, "handle_not_found")

    codeforces.error = CodeforcesUnavailable("secret details")
    response = api.get(f"/users/nobody/{path}")
    assert (response.status_code, response.json()["code"]) == (503, "codeforces_unavailable")
    assert "secret" not in response.text

    codeforces.error, codeforces.submissions = None, []
    response = api.get(f"/users/nobody/{path}")
    assert (response.status_code, response.json()["code"]) == (404, "no_submissions")


def test_invalid_handle_is_rejected_without_asking_codeforces(api, codeforces):
    assert api.get("/users/a;b/summary").status_code == 404
    assert codeforces.calls == []


def test_profile_works_when_only_the_problem_list_fails(api, codeforces):
    def fail():
        raise CodeforcesUnavailable("down")

    codeforces.get_problemset = fail
    assert api.get("/users/tourist/summary").status_code == 200
