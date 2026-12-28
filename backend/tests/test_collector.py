import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.codeforces.client import CodeforcesUnavailable, HandleNotFound
from app.codeforces.schemas import ApiProblemset, ApiRatedUser, ApiRatingChange, ApiSubmission
from app.models import RatingChange, Submission, User
from app.services.collector import collect, prepare, users_to_collect


class FakeClient:
    """Answers like Codeforces. Handles in `errors` raise the given error instead."""

    def __init__(self, submission):
        self.submission = submission
        self.errors = {}
        self.requested = []  # handles whose submissions were asked for
        self.setup_calls = 0

    def get_problemset(self):
        self.setup_calls += 1
        problem = {"contestId": 1, "index": "A", "name": "One", "tags": []}
        return ApiProblemset.model_validate({"problems": [problem], "problemStatistics": []})

    def get_rated_users(self):
        self.setup_calls += 1
        return [ApiRatedUser(handle=f"user{i}", rating=1500, maxRating=1500) for i in range(8)]

    def get_submissions(self, handle):
        self.requested.append(handle)
        # A different id for every user: submission ids are unique on Codeforces.
        id_ = 1000 + int(handle.removeprefix("user"))
        return [ApiSubmission.model_validate({**self.submission, "id": id_})]

    def get_rating_changes(self, handle):
        # Raised here, on the second request, so the user is already half fetched.
        if handle in self.errors:
            raise self.errors[handle]
        return [
            ApiRatingChange(contestId=1, ratingUpdateTimeSeconds=1, oldRating=0, newRating=1500)
        ]


@pytest.fixture
def client(load_fixture):
    return FakeClient(load_fixture("user_status.json")["result"][-1])


def run(engine, client, limit=None, retry_failed=False):
    prepare(engine, client)
    return collect(engine, client, users_to_collect(engine, limit, retry_failed))


def count(engine, model, *conditions):
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(model).where(*conditions))


def test_limit_takes_the_first_users_and_a_rerun_does_nothing(engine, client):
    assert run(engine, client, limit=5).done == 5
    assert run(engine, client, limit=5).done == 0
    assert len(client.requested) == 5
    assert client.setup_calls == 2  # the problem list and the user list, once each
    assert count(engine, User) == 8  # the whole sample is stored, so the full run can go on

    assert run(engine, client).done == 3
    assert count(engine, Submission) == count(engine, RatingChange) == 8


def test_stopping_midway_loses_only_the_current_user(engine, client):
    prepare(engine, client)
    with Session(engine) as session:
        third = session.scalar(select(User.handle).where(User.sample_order == 3))
    client.errors = {third: KeyboardInterrupt()}
    with pytest.raises(KeyboardInterrupt):
        run(engine, client)
    assert count(engine, User, User.fetch_status == "done") == 2
    assert count(engine, Submission) == 2  # nothing half-saved for the third user

    client.errors = {}
    assert run(engine, client).done == 6
    assert count(engine, Submission) == 8
    assert sorted(client.requested) == sorted([f"user{i}" for i in range(8)] + [third])


def test_an_error_while_saving_undoes_the_whole_user(engine, client, monkeypatch):
    prepare(engine, client)
    ids = users_to_collect(engine, 1, False)

    def save_then_crash(session, user, submissions, changes):
        session.add(RatingChange(user_id=user.id, contest_id=9, updated_at=func.now(),
                                 old_rating=0, new_rating=1))  # fmt: skip
        session.flush()
        raise RuntimeError("crash")

    monkeypatch.setattr("app.services.collector.save_user_history", save_then_crash)
    with pytest.raises(RuntimeError):
        collect(engine, client, ids)
    assert count(engine, RatingChange) == 0
    assert users_to_collect(engine, 1, False) == ids


def test_failed_users_are_retried_only_when_asked_and_missing_ones_never(engine, client):
    client.errors = {"user1": CodeforcesUnavailable("down"), "user2": HandleNotFound("gone")}
    result = run(engine, client)
    assert (result.done, result.failed, result.not_found) == (6, 1, 1)
    with Session(engine) as session:
        user1 = session.scalar(select(User).where(User.handle == "user1"))
        assert (user1.fetch_status, user1.last_error) == ("failed", "down")

    client.errors = {}
    assert run(engine, client).done == 0
    assert run(engine, client, retry_failed=True).done == 1
    assert count(engine, User, User.fetch_status == "not_found") == 1


def test_stops_after_five_failures_in_a_row(engine, client):
    client.errors = {f"user{i}": CodeforcesUnavailable("down") for i in range(8)}
    result = run(engine, client)
    assert result.stopped_early
    assert result.failed == 5
    assert count(engine, User, User.fetch_status == "pending") == 3


def test_a_looked_up_user_who_is_drawn_becomes_sampled(engine, client):
    with Session(engine) as session, session.begin():
        session.add(User(handle="USER3", source="on_demand", fetch_status="done"))
    prepare(engine, client)
    assert count(engine, User) == 8
    assert count(engine, User, User.source == "sampled") == 8
    assert len(users_to_collect(engine, None, False)) == 8  # and gets collected like the others
