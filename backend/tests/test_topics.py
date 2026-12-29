from datetime import UTC, datetime, timedelta

import pytest

from app.services.topics import (
    Attempt,
    ProblemResult,
    expected_solve_rate,
    first_attempts,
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
    assert (topics["dp"].label, topics["math"].label) == ("strength", "focus")


def test_solving_everything_equally_well_gives_no_strengths():
    topics = by_tag([result("dp")] * 10 + [result("math")] * 10)
    assert {topic.label for topic in topics.values()} == {"other"}


def solved_out_of_ten(counts):
    """Ten equally hard problems for each tag, with this many of them solved."""
    results = []
    for tag, solved in counts.items():
        results += [result(tag, solved=i < solved) for i in range(10)]
    return by_tag(results)


def tags_with(topics, label):
    return [topic.tag for topic in topics.values() if topic.label == label]


def test_only_the_three_lowest_and_three_highest_topics_get_a_label():
    # 5 of 10 is exactly average here.
    topics = solved_out_of_ten({"a": 1, "b": 2, "c": 3, "d": 4, "e": 6, "f": 7, "g": 8, "h": 9})
    assert tags_with(topics, "focus") == ["a", "b", "c"]
    assert tags_with(topics, "other") == ["d", "e"]
    assert tags_with(topics, "strength") == ["f", "g", "h"]


def test_a_topic_above_zero_is_never_a_focus_area():
    topics = solved_out_of_ten({"a": 1, "b": 6, "c": 6, "d": 7})
    assert tags_with(topics, "focus") == ["a"]
    assert tags_with(topics, "strength") == ["b", "c", "d"]


def test_rounding_errors_do_not_create_focus_areas():
    # Every topic has the same mix of ratings, so every true score is 0.
    ratings = [800, 1100, 1300, 1700, 1900]
    topics = by_tag([result(tag, problem_rating=r) for tag in "abcd" for r in ratings])
    assert {topic.label for topic in topics.values()} == {"other"}


def test_first_attempts_ignores_what_is_not_an_attempt():
    first = first_attempts(attempts("COMPILATION_ERROR", None, "WRONG_ANSWER", "OK"))
    assert first[1].verdict == "WRONG_ANSWER"
    assert first_attempts(attempts("COMPILATION_ERROR")) == {}


def test_needs_five_rated_problems():
    assert by_tag([result()] * 4)["dp"].label == "not_enough_data"
    assert by_tag([result()] * 5)["dp"].label == "other"
    unrated = [result(problem_rating=None)]
    topic = by_tag([result()] * 4 + unrated)["dp"]
    assert (topic.attempted, topic.label) == (5, "not_enough_data")


def test_unrated_user_falls_back_to_current_rating_or_gets_no_label():
    results = [result(user_rating=None)] * 5
    assert by_tag(results, current_rating=1200)["dp"].score is not None
    assert by_tag(results, current_rating=None)["dp"].label == "not_enough_data"


def test_special_is_not_a_topic_and_order_is_lowest_first():
    results = (
        [result("*special")] * 5 + [result("dp")] * 5 + [result("math", solved=False)] * 5
        + [result("trees")]
    )  # fmt: skip
    assert [topic.tag for topic in topic_stats(results, 1200)] == ["math", "dp", "trees"]
