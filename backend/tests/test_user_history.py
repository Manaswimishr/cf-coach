import pytest
from pydantic import TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.codeforces.schemas import ApiRatingChange, ApiSubmission
from app.models import Problem, RatingChange, Submission, User
from app.services.user_history import RatingTimeline, save_user_history

# Times of the first two rating changes in fixtures/user_rating.json
FIRST_CHANGE = 1267124400  # new rating 1602
SECOND_CHANGE = 1270748700  # new rating 1764


@pytest.fixture
def submissions(load_fixture):
    data = load_fixture("user_status.json")["result"]
    return TypeAdapter(list[ApiSubmission]).validate_python(data)


@pytest.fixture
def rating_changes(load_fixture):
    data = load_fixture("user_rating.json")["result"]
    return TypeAdapter(list[ApiRatingChange]).validate_python(data)


@pytest.fixture
def session(engine):
    with Session(engine) as session:
        yield session


@pytest.fixture
def user(session):
    user = User(handle="tourist", source="sampled", rating=3408)
    session.add(user)
    session.flush()
    return user


@pytest.mark.parametrize(
    ("time", "expected"),
    [
        (FIRST_CHANGE - 1, None),  # before the first contest: unrated
        (FIRST_CHANGE, 1602),  # exactly at the change: the new rating counts
        (SECOND_CHANGE - 1, 1602),  # must not see the next, future change
        (SECOND_CHANGE, 1764),
        (SECOND_CHANGE * 2, 3408),  # after the last change
    ],
)
def test_rating_at(rating_changes, time, expected):
    # Reversed, to prove that the result does not depend on the API's order.
    assert RatingTimeline(rating_changes[::-1]).rating_at(time) == expected


def test_rating_at_is_none_for_a_user_without_contests():
    assert RatingTimeline([]).rating_at(FIRST_CHANGE) is None


def test_team_submissions_are_detected_by_team_id_or_member_count(submissions):
    assert sum(s.author.is_team for s in submissions) == 2
    party = submissions[-1].author
    assert not party.is_team
    assert party.model_copy(update={"team_id": 7}).is_team
    assert party.model_copy(update={"members": party.members * 2}).is_team


def test_saves_solo_submissions_with_the_rating_at_that_time(
    session, user, submissions, rating_changes
):
    counts = save_user_history(session, user, submissions, rating_changes)

    assert (counts.saved, counts.team, counts.no_contest) == (7, 2, 0)
    team_ids = {s.id for s in submissions if s.author.is_team}
    saved_ids = set(session.scalars(select(Submission.id)))
    assert saved_ids == {s.id for s in submissions} - team_ids

    # Sent before the first rating change, so the rating is unknown, not today's 3408.
    assert session.get(Submission, 7994).rating_at_submission is None
    assert session.get(Submission, 401152398).rating_at_submission == 3408
    assert user.fetch_status == "done"


def test_unlisted_problems_are_kept_and_flagged(session, user, submissions, rating_changes):
    save_user_history(session, user, submissions, rating_changes)
    gym = session.scalar(select(Problem).where(Problem.contest_id == 103104))
    assert (gym.in_problemset, gym.rating, gym.tags) == (False, None, [])


def test_submissions_without_a_contest_are_skipped_and_counted(
    session, user, submissions, rating_changes
):
    submissions[-1].problem.contest_id = None
    counts = save_user_history(session, user, submissions, rating_changes)
    assert (counts.saved, counts.no_contest) == (6, 1)


def test_saving_twice_creates_no_duplicates(session, user, submissions, rating_changes):
    for _ in range(2):
        save_user_history(session, user, submissions, rating_changes)
    assert session.scalar(select(func.count()).select_from(Submission)) == 7
    assert session.scalar(select(func.count()).select_from(RatingChange)) == 5


def test_user_with_no_history_is_done(session, user):
    assert save_user_history(session, user, [], []).saved == 0
    assert user.fetch_status == "done"
