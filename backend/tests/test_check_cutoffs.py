from datetime import timedelta

import check_cutoffs
import pytest
from sqlalchemy.orm import Session

from app.models import Problem, RatingChange, Submission, User
from app.services.profile import load_attempts
from periods import TEST_START, VALIDATION_START

DAY = timedelta(days=1)


@pytest.fixture
def session(engine):
    with Session(engine) as session:
        yield session


def add_user(session, handle="someone", source="sampled"):
    user = User(handle=handle, source=source, fetch_status="done", fetched_at=TEST_START + 60 * DAY)
    session.add(user)
    session.flush()
    return user


def add_submissions(session, user, times, first_id=1, verdict="OK"):
    """One submission on a new problem at each of these times."""
    for id_, time in enumerate(times, start=first_id):
        problem = Problem(contest_id=id_, index="A", name=str(id_), rating=1200, tags=["dp"],
                          in_problemset=True)  # fmt: skip
        session.add(problem)
        session.flush()
        session.add(
            Submission(id=id_, user_id=user.id, problem_id=problem.id, created_at=time,
                       verdict=verdict, language="C++", participant_type="PRACTICE",
                       passed_test_count=1, time_ms=1, memory_bytes=1, rating_at_submission=1200)
        )  # fmt: skip
    session.flush()


def test_load_attempts_stops_exactly_at_the_given_moment(session):
    user = add_user(session)
    second = timedelta(seconds=1)
    add_submissions(session, user, [TEST_START - second, TEST_START, TEST_START + second])
    assert len(load_attempts(session, user.id)) == 3
    assert len(load_attempts(session, user.id, before=TEST_START)) == 1


def test_rating_before_ignores_the_present_and_the_future(session):
    user = add_user(session)
    for contest, (days, rating) in enumerate([(-20, 1300), (-10, 1400), (0, 1500), (5, 1600)]):
        session.add(
            RatingChange(user_id=user.id, contest_id=contest, old_rating=0, new_rating=rating,
                         updated_at=VALIDATION_START + days * DAY)
        )  # fmt: skip
    session.flush()
    assert check_cutoffs.rating_before(session, user.id, VALIDATION_START) == 1400
    assert check_cutoffs.rating_before(session, user.id, VALIDATION_START - 30 * DAY) is None


def test_scores_do_not_change_when_the_future_changes(session):
    user = add_user(session)
    add_submissions(session, user, [VALIDATION_START - n * DAY for n in range(1, 8)])
    before = check_cutoffs.scores_at(load_attempts(session, user.id), 1200, VALIDATION_START)
    add_submissions(
        session, user, [VALIDATION_START + n * DAY for n in range(9)], first_id=50,
        verdict="WRONG_ANSWER",
    )  # fmt: skip
    after = check_cutoffs.scores_at(load_attempts(session, user.id), 1200, VALIDATION_START)
    assert before == after
    assert list(before) == ["dp"]


def test_summary_uses_only_sampled_users_and_never_the_test_period(
    session, engine, monkeypatch, capsys
):
    def summary():
        session.commit()
        monkeypatch.setattr(check_cutoffs, "get_engine", lambda: engine)
        check_cutoffs.main()
        return capsys.readouterr().out

    user = add_user(session)
    session.add(RatingChange(user_id=user.id, contest_id=1, old_rating=0, new_rating=1200,
                             updated_at=VALIDATION_START - 300 * DAY))  # fmt: skip
    add_submissions(session, user, [VALIDATION_START - n * DAY for n in range(1, 8)])
    first = summary()
    assert "1 rated users" in first
    assert "someone" not in first  # no handles in the text that gets pasted

    # Neither a looked-up user nor anything in the test period may change the result.
    visitor = add_user(session, "visitor", source="on_demand")
    add_submissions(session, visitor, [VALIDATION_START - n * DAY for n in range(1, 8)], 100)
    add_submissions(session, user, [TEST_START + n * DAY for n in range(9)], 200, "WRONG_ANSWER")
    assert summary() == first
