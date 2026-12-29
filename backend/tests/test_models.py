"""Tests for the Phase 4 models in /ml."""

import random
from datetime import timedelta

import evaluate
import final_test
import numpy as np
import pytest
import ranking
import solve_model
import train
from sqlalchemy import insert
from sqlalchemy.orm import Session

from app.models import Problem, RatingChange, Submission, User
from app.services.bulk import insert_rows
from app.services.solve_features import FEATURES, solve_features
from app.services.history import DAY, NEVER, History, load_history
from periods import ATTEMPT_TRAINING_START, TEST_START, VALIDATION_END, VALIDATION_START

C1 = int(VALIDATION_START.timestamp())
C2 = int(VALIDATION_END.timestamp())
TAGS = ["dp", "graphs", "greedy", "math", "strings", "*special"]


def submission(id_, user_id, problem_id, when, verdict="OK", rating=1200):
    return {
        "id": id_, "user_id": user_id, "problem_id": problem_id, "created_at": when,
        "verdict": verdict, "language": "C++", "participant_type": "PRACTICE",
        "passed_test_count": 1, "time_ms": 1, "memory_bytes": 1, "rating_at_submission": rating,
    }  # fmt: skip


@pytest.fixture
def world(engine):
    """40 sampled users with random submissions before the test period, always the same ones."""
    rng = random.Random(1)
    start = VALIDATION_START - timedelta(days=500)
    with Session(engine) as session, session.begin():
        insert_rows(session, insert(User), [
            {"handle": f"user{u}", "source": "sampled", "fetch_status": "done"} for u in range(1, 41)
        ])  # fmt: skip
        insert_rows(session, insert(Problem), [
            {"contest_id": p, "index": "A", "name": str(p), "in_problemset": p % 20 != 0,
             "rating": None if p % 15 == 0 else 800 + 100 * (p % 12),
             "tags": rng.sample(TAGS, rng.randint(0, 3))}
            for p in range(1, 151)
        ])  # fmt: skip
        insert_rows(session, insert(RatingChange), [
            {"user_id": u, "contest_id": c, "old_rating": 0, "new_rating": 900 + 15 * u + 10 * c,
             "updated_at": start + timedelta(days=60 * c)}
            for u in range(1, 40) for c in range(9)  # user 40 never has a rating
        ])  # fmt: skip
        rows = []
        for u in range(1, 41):
            for _ in range(120):
                when = start + timedelta(seconds=rng.randrange(527 * DAY))
                verdict = rng.choice(["OK", "OK", "WRONG_ANSWER", "COMPILATION_ERROR", None])
                contest = (when - start).days // 60
                rating = 900 + 15 * u + 10 * contest if u < 40 else None
                rows.append(
                    submission(len(rows) + 1, u, rng.randint(1, 150), when, verdict, rating)
                )
        insert_rows(session, insert(Submission), rows)
    return engine


def load(engine, end=VALIDATION_END) -> History:
    with Session(engine) as session:
        return load_history(session, end)


def small_history(pairs, ratings, tags, user_count=1):
    """Pairs are (user, problem, tried day, solved day or None, rating then), sorted."""
    user, problem, tried, solved, rating = map(list, zip(*pairs))
    names = sorted({tag for problem_tags in tags for tag in problem_tags})
    first_seen = [min([t for p, t in zip(problem, tried) if p == i] or [0]) for i in range(len(tags))]
    return History(
        user_ids=np.arange(user_count),
        problem_ids=np.arange(len(tags)),
        problem_rating=np.array(ratings, dtype=np.float32),
        listed=np.ones(len(tags), dtype=bool),
        tag_names=names,
        has_tag=np.array([[name in problem_tags for name in names] for problem_tags in tags]),
        first_seen=np.array(first_seen) * DAY,
        user=np.array(user),
        problem=np.array(problem),
        tried_at=np.array(tried) * DAY,
        solved_at=np.array([NEVER if s is None else s * DAY for s in solved]),
        rating_then=np.array(rating, dtype=np.float32),
        pair_start=np.searchsorted(user, np.arange(user_count + 1)),
        change_time=np.array([5, 50]) * DAY,
        change_rating=np.array([1200, 1300], dtype=np.float32),
        change_start=np.array([0] + [2] * user_count),
    )


# Features


def test_features_match_a_calculation_by_hand():
    # Problems 0 to 2 are dp and rated like the user, so each solve is expected with 50%.
    history = small_history(
        [(0, 0, 10, 10, 1200), (0, 1, 100, 160, 1200), (0, 2, 120, None, 1200), (0, 3, 150, 150, 1200)],
        ratings=[1200, 1200, 1200, 1400],
        tags=[["dp"], ["dp"], ["dp"], ["dp", "math"]],
    )
    [row] = solve_features(history, *map(np.array, ([0], [3], [150 * DAY], [1200.0])))
    row = dict(zip(FEATURES, row))
    assert row["rating_difference"] == 200
    assert row["rated_contests"] == pytest.approx(np.log1p(2))
    assert row["problems_tried"] == pytest.approx(np.log1p(3))  # not the problem itself
    assert row["solve_rate"] == pytest.approx(2 / 5)  # problem 1 was solved later, on day 160
    assert row["solve_rate_90_days"] == pytest.approx(1 / 4)  # 0 of 2
    # dp: 1 solved - 3 x 0.5 expected = -0.5, divided by 3 + 5. math: nothing yet, 0.
    assert row["tag_result"] == pytest.approx(-0.5 / 8 / 2)
    assert row["problem_popularity"] == 0
    assert row["problem_solve_rate"] == 0.5


def test_problem_features_stop_at_the_start_of_the_month():
    # Day 31 is 1 February 1970. Tries on days 10 and 30 count for a try on day 40, day 35 does not.
    history = small_history(
        [(0, 0, 10, 32, 1200), (1, 0, 30, 30, 1200), (2, 0, 35, 35, 1200), (3, 0, 40, 40, 1200)],
        ratings=[1200], tags=[["dp"]], user_count=4,
    )  # fmt: skip
    [row] = solve_features(history, *map(np.array, ([3], [0], [40 * DAY], [1200.0])))
    row = dict(zip(FEATURES, row))
    assert row["problem_popularity"] == pytest.approx(np.log1p(2))
    assert row["problem_solve_rate"] == pytest.approx(2 / 4)  # solved on day 32: too late


def test_features_are_the_same_when_the_future_is_deleted(world):
    everything, past = load(world), load(world, VALIDATION_START)
    assert len(past.user) < len(everything.user)
    rows = solve_model.solve_rows(past, 0, C1)
    same = solve_model.solve_rows(everything, 0, C1)
    assert len(rows.time) > 500
    np.testing.assert_array_equal(rows.features, same.features)


# Solve model rows


def test_label_is_solved_within_seven_days():
    history = small_history(
        [(0, 0, 20, 27, 1200), (0, 1, 21, 29, 1200), (0, 2, 22, None, 1200)],
        ratings=[1200] * 3, tags=[["dp"]] * 3,
    )  # fmt: skip
    history.first_seen[:] = 0
    assert solve_model.solve_rows(history, 0, 100 * DAY).solved.tolist() == [True, False, False]


def test_rows_look_like_recommendations():
    nan = np.nan
    history = small_history(
        [(0, 0, 20, 20, 1200), (0, 1, 21, 21, nan), (0, 2, 22, 22, 1200), (0, 3, 23, 23, 1200),
         (0, 4, 24, 24, 1200)],
        ratings=[1200, 1200, nan, 1200, 1200], tags=[["dp"]] * 5,
    )  # fmt: skip
    history.first_seen[:] = [6 * DAY, 0, 0, 0, 11 * DAY]  # problem 4 is only 13 days old
    history.listed[3] = False
    assert solve_model.solve_rows(history, 0, 100 * DAY).time.tolist() == [20 * DAY]


def test_rows_whose_result_is_not_known_yet_are_left_out(world):
    rows = solve_model.solve_rows(load(world), 0, C2)
    training = train.training_rows(rows, C1)
    assert training.time.max() < C1 - 7 * DAY
    validation = rows.between(C1, C2)
    assert C1 <= validation.time.min() and validation.time.max() < C2 - 7 * DAY


def test_margins_compare_models_on_the_same_users(world):
    rows = solve_model.solve_rows(load(world), 0, C2)
    values = np.random.default_rng(0).random(len(rows.time))
    result = solve_model.auc_with_margins(
        rows, {"a": values, "same order": values * 2, "perfect": rows.solved * 1.0}, "a", repeats=20
    )
    assert result["same order"][2:] == (0, 0)
    assert result["perfect"][0] == 1
    assert result["a"][1] > 0


# Ranking


def test_snapshot_agrees_with_the_phase_3_evaluation(world):
    """Two separate calculations, one with SQL and objects and one with arrays."""
    with Session(world) as session:
        old = evaluate.load_data(session, VALIDATION_START, VALIDATION_END)
    old_users = evaluate.users_who_can_be_hit(old)
    history = load(world)
    new = ranking.take_snapshot(history, C1, C2)
    ids = history.problem_ids[new.problem]

    assert ids.tolist() == [candidate.problem_id for candidate in old.candidates]
    assert new.popularity.tolist() == [candidate.popularity for candidate in old.candidates]
    assert len(new.user) == len(old_users) > 20
    for row, user in enumerate(old_users):
        assert new.rating[row] == user.rating
        assert set(ids[new.tried[row]]) == user.tried
        assert set(ids[new.attempted[row]]) == user.attempted & set(ids)
        focus = [any(t in user.focus_areas for t in c.tags) for c in old.candidates]
        assert new.focus[row].tolist() == focus
    for rating_range in evaluate.RANGES:
        assert ranking.hits(
            new, new.popularity, ranking.allowed_table(new, rating_range)
        ) == evaluate.hits(evaluate.POPULAR_IN_RANGE, rating_range, old_users, old.candidates)


def test_similar_users_by_hand():
    # User 0 tried problems 0 and 1. User 1 tried 0, 1 and 2. User 2 tried 1, 3, 4 and 5.
    pairs = [(0, 0), (0, 1), (1, 0), (1, 1), (1, 2), (2, 1), (2, 3), (2, 4), (2, 5)]
    history = small_history(
        [(u, p, 200 if p == 3 else 10, None, 1200) for u, p in pairs],
        ratings=[1200] * 6, tags=[["dp"]] * 6, user_count=3,
    )  # fmt: skip
    empty = np.zeros((1, 6), dtype=bool)
    snapshot = ranking.Snapshot(
        cutoff=210 * DAY, problem=np.arange(6), popularity=np.zeros(6), user=np.array([0]),
        rating=np.array([1200]), attempted=empty, tried=empty, focus=empty, difference=empty,
    )  # fmt: skip
    first, second = 2 / np.sqrt(2 * 3), 1 / np.sqrt(2 * 4)
    [scores] = ranking.similar_user_scores(history, snapshot, 50, None)
    assert scores == pytest.approx([first, first + second, first, second, second, second])
    [scores] = ranking.similar_user_scores(history, snapshot, 1, None)  # only the closest user
    assert scores == pytest.approx([first, first, first, 0, 0, 0])
    [scores] = ranking.similar_user_scores(history, snapshot, 50, 90)  # only recent tries
    assert scores == pytest.approx([0, 0, 0, second, 0, 0])


def test_scores_are_the_same_when_the_future_is_deleted(world):
    everything, past = load(world), load(world, VALIDATION_START)
    snapshot = ranking.take_snapshot(everything, C1, C2)
    for history_function in (
        lambda h: ranking.recent_popularity(h, snapshot, 60),
        lambda h: ranking.similar_user_scores(h, snapshot, 10, None),
        lambda h: ranking.similar_user_scores(h, snapshot, 10, 90),
        lambda h: ranking.focus_table(h, C1, snapshot.user, snapshot.rating, snapshot.problem),
    ):
        np.testing.assert_array_equal(history_function(everything), history_function(past))


def test_every_input_belongs_to_one_ablation_group():
    inputs = [name for group in ranking.GROUPS.values() for name in group]
    assert ranking.AttemptModel().inputs == inputs
    assert len(inputs) == len(set(inputs))
    without = ranking.AttemptModel(without="popularity").inputs
    assert set(inputs) - set(without) == {"popularity", "recent_popularity"}


def test_the_attempt_model_learns_from_the_weeks_before_validation():
    assert VALIDATION_START - ATTEMPT_TRAINING_START == VALIDATION_END - VALIDATION_START


# The whole script


@pytest.fixture
def report(world, monkeypatch, capsys):
    monkeypatch.setattr(train, "get_engine", lambda: world)
    monkeypatch.setattr(
        train, "XGBOOST_SETTINGS", [{"n_estimators": 10, "max_depth": 3, "min_child_weight": 1}]
    )

    def run():
        train.main()
        return capsys.readouterr().out.split("Total time")[0]

    return run


def test_report_is_repeatable_and_ignores_test_period_and_looked_up_users(report, world):
    first = report()
    assert "without solve probability" in first
    assert "user1" not in first  # no handles in the text that gets pasted
    assert report() == first

    with Session(world) as session, session.begin():
        visitor = User(handle="visitor", source="on_demand", fetch_status="done")
        session.add(visitor)
        session.flush()
        rows = [
            submission(10_000 + p, visitor.id, p, VALIDATION_START - timedelta(days=p))
            for p in range(1, 100)
        ]
        rows += [
            submission(20_000 + 200 * u + p, u, p, TEST_START + timedelta(hours=p))
            for u in range(1, 20)
            for p in range(1, 100)
        ]
        insert_rows(session, insert(Submission), rows)
        session.add(RatingChange(user_id=1, contest_id=99, old_rating=0, new_rating=3000,
                                 updated_at=TEST_START))  # fmt: skip
    assert report() == first


# The final test


@pytest.fixture
def final(world, monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(final_test, "get_engine", lambda: world)
    monkeypatch.setattr(final_test, "RESULT_FILE", tmp_path / "data" / "result.txt")

    def run(*arguments):
        final_test.main(list(arguments))
        return capsys.readouterr().out

    return run


def add_test_period(world, first_id=50_000):
    with Session(world) as session, session.begin():
        insert_rows(session, insert(Submission), [
            submission(first_id + 200 * u + p, u, p, TEST_START + timedelta(hours=5 * p),
                       "OK" if (u + p) % 3 else "WRONG_ANSWER")
            for u in range(1, 40) for p in range(u, 100, 7)
        ])  # fmt: skip


def test_rehearsal_gives_the_same_hit_rates_as_train(final, report, monkeypatch):
    """With the frozen settings as the only choice, both scripts must agree."""
    monkeypatch.setattr(train, "XGBOOST_SETTINGS", [final_test.XGBOOST])
    monkeypatch.setattr(train, "RANGES", [(-100, 200)])
    monkeypatch.setattr(train, "RECENT_DAYS", [30])
    monkeypatch.setattr(train, "NEIGHBORS", [50])
    monkeypatch.setattr(train, "NEIGHBOR_DAYS", [90])
    monkeypatch.setattr(final_test, "POPULAR_RANGE", (-100, 200))
    monkeypatch.setattr(final_test, "RECENT_RANGE", (-100, 200))
    # In this random world, logistic regression may win. The final test always uses XGBoost.
    choose = train.compare_solve_models
    monkeypatch.setattr(
        train, "compare_solve_models", lambda *args: choose(*args) and ("xgboost", final_test.XGBOOST)
    )

    def comparison(text):
        lines = text.split("[B3]")[1].split("[B4]")[0].splitlines()
        return [line for line in lines if "50-85%" not in line]

    assert comparison(final()) == comparison(report())


def test_rehearsal_ignores_the_test_period_and_saves_nothing(final, world):
    before = final()
    add_test_period(world)
    assert final() == before
    assert not final_test.RESULT_FILE.exists()


def test_the_final_test_runs_once_and_keeps_its_result(final, world):
    add_test_period(world)
    first = final("--final-test")
    assert "FINAL TEST  30 Nov 2026 to 28 Dec 2026" in first
    with Session(world) as session, session.begin():
        session.query(Submission).filter(Submission.id >= 50_000, Submission.user_id < 20).delete()
    again = final("--final-test")
    assert "already run" in again
    assert first.strip() in again
