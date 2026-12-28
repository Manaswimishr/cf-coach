from datetime import UTC, datetime, timedelta

import pytest

from app.services.topics import (
    Attempt,
    ProblemResult,
    expected_solve_rate,
    label_for,
    summarize_problems,
    topic_stats,
)

START = datetime(2026, 1, 1, tzinfo=UTC)


def attempts(*verdicts, problem_id=1, rating_at_submission=1200):
    """Attempts on one problem, one minute apart."""
    return [
        Attempt(problem_id, 1200, ["dp"], verdict, START + timedelta(minutes=i), rating_at_submission)
        for i, verdict in enumerate(verdicts)
    ]


def result(tag="dp", solved=True, problem_rating=1200, user_rating=1200, wrong=0):
    return ProblemResult(problem_rating, [tag], user_rating, START if solved else None, wrong)


def by_tag(results, current_rating=1200):
    return {topic.tag: topic for topic in topic_stats(results, current_rating)}


def test_counts_wrong_attempts_before_the_first_accepted_only():
    [r] = summarize_problems(attempts("WRONG_ANSWER", "TIME_LIMIT_EXCEEDED", "OK", "WRONG_ANSWER", "OK"))
    assert r.wrong_attempts == 2
    assert r.solved_at == START + timedelta(minutes=2)


def test_compilation_errors_and_unjudged_submissions_are_not_attempts():
    ignored = ["COMPILATION_ERROR", "SKIPPED", "TESTING", None]
    assert summarize_problems(attempts(*ignored)) == []
    [r] = summarize_problems(attempts(*ignored, "OK"))
    assert r.wrong_attempts == 0


def test_user_rating_comes_from_the_first_attempt():
    first = attempts("WRONG_ANSWER", rating_at_submission=1100)
    later = attempts("OK", rating_at_submission=1500)
    [r] = summarize_problems(first + later)
    assert r.user_rating == 1100


def test_expected_solve_rate():
    assert expected_solve_rate(1200, 1200) == 0.5
    assert expected_solve_rate(1600, 1200) == pytest.approx(1 / 11)
    assert expected_solve_rate(800, 1200) == pytest.approx(10 / 11)


def test_basic_statistics():
    topic = by_tag([result(wrong=3), result(problem_rating=1400, wrong=0), result(solved=False, wrong=9)])["dp"]
    assert (topic.attempted, topic.solved) == (3, 2)
    assert topic.solve_rate == pytest.approx(2 / 3)
    assert topic.average_solved_rating == 1300
    assert topic.average_wrong_attempts == 1.5  # the unsolved problem is not included


def test_score_matches_a_calculation_by_hand():
    # All problems are rated like the user, so expected = 0.5: solved gives +0.5, unsolved -0.5.
    # The average over all 20 problems is 0, so nothing is subtracted.
    topics = by_tag([result("dp")] * 10 + [result("math", solved=False)] * 10)
    assert topics["dp"].score == pytest.approx(10 * 0.5 / 15)
    assert topics["math"].score == pytest.approx(-10 * 0.5 / 15)
    assert (topics["dp"].label, topics["math"].label) == ("strong", "weak")


def test_solving_everything_equally_well_is_average_not_strong():
    topics = by_tag([result("dp")] * 10 + [result("math")] * 10)
    assert {topic.label for topic in topics.values()} == {"average"}


@pytest.mark.parametrize(
    ("score", "label"),
    [(-0.1, "weak"), (-0.099, "average"), (0.099, "average"), (0.1, "strong"), (None, "not_enough_data")],
)
def test_cutoffs(score, label):
    assert label_for(score) == label


def test_needs_five_rated_problems():
    assert by_tag([result()] * 4)["dp"].label == "not_enough_data"
    assert by_tag([result()] * 5)["dp"].label == "average"
    unrated = [result(problem_rating=None)]
    topic = by_tag([result()] * 4 + unrated)["dp"]
    assert (topic.attempted, topic.label) == (5, "not_enough_data")


def test_unrated_user_falls_back_to_current_rating_or_gets_no_label():
    results = [result(user_rating=None)] * 5
    assert by_tag(results, current_rating=1200)["dp"].score is not None
    assert by_tag(results, current_rating=None)["dp"].label == "not_enough_data"


def test_special_is_not_a_topic_and_order_is_weakest_first():
    results = (
        [result("*special")] * 5 + [result("dp")] * 5 + [result("math", solved=False)] * 5
        + [result("trees")]
    )  # fmt: skip
    assert [topic.tag for topic in topic_stats(results, 1200)] == ["math", "dp", "trees"]
