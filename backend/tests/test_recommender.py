from datetime import timedelta

import evaluate
import pytest
from sqlalchemy.orm import Session

from app.models import Problem, RatingChange, Submission, User
from app.services.recommender import Candidate, load_candidates, problems_in_range, recommend
from periods import TEST_START, VALIDATION_END, VALIDATION_START

DAY = timedelta(days=1)
OLD = VALIDATION_START - 100 * DAY


@pytest.fixture
def session(engine):
    with Session(engine) as session:
        yield session


class Store:
    """Short ways to put rows into the test database."""

    def __init__(self, session):
        self.session = session
        self.submissions = 0

    def user(self, handle, rating=1200, source="sampled"):
        user = User(handle=handle, source=source, fetch_status="done")
        self.session.add(user)
        self.session.flush()
        if rating:
            self.rating(user, rating, OLD, contest=1)
        return user

    def rating(self, user, rating, when, contest):
        self.session.add(RatingChange(user_id=user.id, contest_id=contest, updated_at=when,
                                      old_rating=0, new_rating=rating))  # fmt: skip
        self.session.flush()

    def problem(self, contest_id, rating=1300, tags=("dp",), listed=True, original=None):
        problem = Problem(contest_id=contest_id, index="A", name=str(contest_id), rating=rating,
                          tags=list(tags), in_problemset=listed, solved_count=99999,
                          canonical_problem_id=original and original.id)  # fmt: skip
        self.session.add(problem)
        self.session.flush()
        return problem

    def submit(self, user, problem, when, verdict="OK"):
        self.submissions += 1
        self.session.add(
            Submission(id=self.submissions, user_id=user.id, problem_id=problem.id, created_at=when,
                       verdict=verdict, language="C++", participant_type="PRACTICE",
                       passed_test_count=1, time_ms=1, memory_bytes=1, rating_at_submission=1200)
        )  # fmt: skip
        self.session.flush()


@pytest.fixture
def store(session):
    return Store(session)


def candidate(id_, rating=1200, tags=("dp",), popularity=1):
    return Candidate(id_, rating, list(tags), popularity)


# Recommending


def test_focus_areas_come_first_then_popularity():
    candidates = [candidate(1, tags=["math"]), candidate(2), candidate(3, tags=["math"]), candidate(4)]
    result = recommend(candidates, set(), 1200, {"dp"}, (0, 200))
    assert [c.problem_id for c in result] == [2, 4, 1, 3]
    result = recommend(candidates, set(), 1200, set(), (0, 200))
    assert [c.problem_id for c in result] == [1, 2, 3, 4]


def test_recommends_ten_new_problems_inside_the_range():
    candidates = [candidate(i) for i in range(20)] + [candidate(50, 1100), candidate(51, 1500)]
    result = recommend(candidates, {0, 1}, 1200, {"dp"}, (0, 200))
    assert [c.problem_id for c in result] == list(range(2, 12))


@pytest.mark.parametrize(
    ("user_rating", "expected"),
    [(1200, [1200, 1400]), (400, [800, 1000]), (3900, [3500])],
)
def test_range_includes_its_ends_and_works_for_extreme_ratings(user_rating, expected):
    ratings = [800, 1000, 1100, 1200, 1400, 1500, 3500]
    candidates = [candidate(rating, rating) for rating in ratings]
    result = problems_in_range(candidates, set(), user_rating, (0, 200))
    assert [c.rating for c in result] == expected


# Candidates


def test_popularity_counts_sampled_users_before_the_cutoff_once(session, store):
    popular, other = store.problem(1), store.problem(2)
    first, second = store.user("a"), store.user("b")
    visitor = store.user("visitor", source="on_demand")
    for user in (first, second):
        store.submit(user, popular, OLD, "WRONG_ANSWER")
        store.submit(user, popular, OLD)
    store.submit(first, other, OLD)
    store.submit(visitor, other, OLD)  # looked up in the app, so not counted
    store.submit(second, other, VALIDATION_START)  # exactly at the cutoff is already too late
    store.submit(second, other, OLD, "COMPILATION_ERROR")
    store.submit(second, other, OLD, None)

    result = load_candidates(session, VALIDATION_START)
    assert [(c.problem_id, c.popularity) for c in result] == [(popular.id, 2), (other.id, 1)]


def test_only_listed_rated_problems_that_are_old_enough(session, store):
    user = store.user("a")
    good = store.problem(1)
    store.submit(user, good, VALIDATION_START - 14 * DAY)
    store.submit(user, store.problem(2), VALIDATION_START - 13 * DAY)  # may be too new
    store.submit(user, store.problem(3, rating=None), OLD)
    store.submit(user, store.problem(4, listed=False), OLD)
    assert [c.problem_id for c in load_candidates(session, VALIDATION_START)] == [good.id]


def test_a_twin_counts_for_the_original_problem(session, store):
    original = store.problem(10)
    twin = store.problem(11, rating=None, listed=False, original=original)
    store.submit(store.user("a"), twin, OLD)
    store.submit(store.user("b"), original, OLD)
    [result] = load_candidates(session, VALIDATION_START)
    assert (result.problem_id, result.popularity) == (original.id, 2)


# Evaluation


def test_random_hit_chance():
    problems = [candidate(i) for i in range(20)]
    assert evaluate.random_hit_chance(problems, {5}) == pytest.approx(10 / 20)
    assert evaluate.random_hit_chance(problems, {99}) == 0
    assert evaluate.random_hit_chance(problems[:8], {5}) == 1  # fewer than 10: all are picked
    assert evaluate.random_hit_chance([], {5}) == 0


def test_users_are_described_as_they_were_at_the_start(session, store):
    user = store.user("a", rating=1200)
    store.rating(user, 1900, VALIDATION_START + DAY, contest=2)
    known, new, newest = store.problem(1), store.problem(2), store.problem(3)
    store.submit(store.user("other"), new, OLD)
    store.submit(user, known, OLD, "WRONG_ANSWER")
    store.submit(user, known, VALIDATION_START + DAY)  # attempted before, so not new
    store.submit(user, new, VALIDATION_START)
    store.submit(user, newest, VALIDATION_START + DAY)  # nobody tried it before, so no candidate
    store.user("unrated", rating=None)

    data = evaluate.load_data(session, VALIDATION_START, VALIDATION_END)
    assert data.unrated == 1
    assert data.users[0].rating == 1200
    assert data.users[0].attempted == {known.id}
    assert data.users[0].tried == {new.id}


@pytest.fixture
def report(session, store, engine, monkeypatch, capsys):
    """A small world with a hit in it. Returns a function that runs the evaluation."""
    monkeypatch.setattr(evaluate, "get_engine", lambda: engine)
    store.someone, store.other = store.user("someone"), store.user("other")
    # Someone solves math but not dp, so dp is a focus area.
    for contest in range(10):
        math, dp = store.problem(contest, tags=["math"]), store.problem(100 + contest)
        store.submit(store.someone, math, OLD)
        store.submit(store.someone, dp, OLD, "WRONG_ANSWER")
    store.later = [store.problem(200 + i, tags=["math" if i % 2 else "dp"]) for i in range(30)]
    for problem in store.later:
        store.submit(store.other, problem, OLD)
    store.submit(store.someone, store.later[16], VALIDATION_START + DAY)  # the 9th dp problem

    def run(*arguments):
        session.commit()
        evaluate.main(list(arguments))
        return capsys.readouterr().out

    return run


def test_baseline_finds_a_focus_area_problem_that_popularity_misses(report):
    text = report()
    # All problems are equally popular, so they are ordered by id. Of the 30 problems that are new to
    # someone, they tried number 17. That is too late for the popular top 10, but it is the 9th dp
    # problem. Random picks 10 of 30, so its chance is 1/3.
    assert "1 evaluated, 50 candidate problems" in text
    rates = {
        line[:18].strip(): line[32:].split("%")[0].strip()
        for line in text.split("[3]")[1].split("Difference")[0].splitlines()
    }
    assert rates["random in range"] == "33.3"
    assert rates["most popular"] == rates["popular in range"] == "0.0"
    assert rates["baseline"] == "100.0"
    assert "someone" not in text  # no handles in the text that gets pasted


def test_validation_never_uses_the_test_period(report, store):
    before = report()
    assert "TEST" not in before
    for problem in store.later:
        store.submit(store.someone, problem, TEST_START)
        store.submit(store.other, problem, TEST_START + DAY)
    store.rating(store.someone, 2500, TEST_START + DAY, contest=5)
    assert report() == before


def test_the_future_changes_hits_but_never_recommendations(report, store, session):
    def recommendations():
        data = evaluate.load_data(session, VALIDATION_START, VALIDATION_END)
        return [
            recommend(data.candidates, user.attempted, user.rating, user.focus_areas, (0, 200))
            for user in data.users
        ]

    before = recommendations()
    assert before[0][0].tags == ["dp"]
    for problem in store.later[:9]:
        store.submit(store.someone, problem, VALIDATION_START, "WRONG_ANSWER")
    store.rating(store.someone, 2500, VALIDATION_START, contest=5)
    assert recommendations() == before


def test_looked_up_users_change_nothing(report, store):
    before = report()
    visitor = store.user("visitor", source="on_demand")
    for problem in store.later:
        store.submit(visitor, problem, OLD if problem.id % 2 else VALIDATION_START)
    assert report() == before


def test_the_final_test_must_be_asked_for(report, store):
    store.submit(store.someone, store.later[0], TEST_START + DAY)
    assert "\nTEST\n" in report("--final-test")
