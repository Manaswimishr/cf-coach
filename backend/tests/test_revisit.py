from datetime import UTC, datetime, timedelta

import pytest

from app.services.revisit import DONE, FAILED, SOLVED, due_date

START = datetime(2026, 1, 1, 12, tzinfo=UTC)


def day(number, hours=0):
    return START + timedelta(days=number, hours=hours)


def due(*events):
    """The due day, counted from the start. Events are (day, kind) or (day, hours, kind)."""
    result = due_date([(day(*when), kind) for *when, kind in events])
    return None if result is None else (result - START) / timedelta(days=1)


# Which problems are on the list?


def test_an_unsolved_problem_is_due_three_days_after_the_last_attempt():
    assert due((0, FAILED)) == 3
    assert due((0, FAILED), (2, FAILED)) == 5


@pytest.mark.parametrize(("failed", "expected"), [(0, None), (1, None), (2, None), (3, 3), (5, 3)])
def test_solved_in_one_sitting_needs_three_failed_attempts(failed, expected):
    assert due(*[(0, FAILED)] * failed, (0, SOLVED)) == expected


def test_never_tried():
    assert due() is None


# Reviews


def test_done_makes_the_pauses_longer_and_then_the_problem_leaves():
    assert due((0, FAILED), (3, DONE)) == 10
    assert due((0, FAILED), (3, DONE), (10, DONE)) == 31
    assert due((0, FAILED), (3, DONE), (10, DONE), (31, DONE)) is None


def test_a_new_solve_counts_as_done():
    assert due((0, FAILED), (4, SOLVED)) == 11  # first solve of a listed problem
    hard = [(0, FAILED)] * 3 + [(0, SOLVED)]
    assert due(*hard, (3, SOLVED)) == 10
    assert due(*hard, (2, SOLVED)) == 9  # also a little before it is due
    assert due(*hard, (3, SOLVED), (10, SOLVED), (31, SOLVED)) is None


def test_only_a_failed_attempt_starts_again():
    reviewed = [(0, FAILED), (3, DONE), (10, SOLVED)]
    assert due(*reviewed) == 31
    assert due(*reviewed, (20, FAILED)) == 23
    assert due(*reviewed, (31, DONE), (40, FAILED)) == 43  # even after it had left the list


def test_a_failed_attempt_on_a_problem_that_was_never_listed_changes_nothing():
    assert due((0, SOLVED), (5, FAILED)) is None
    assert due((0, FAILED), (0, 1, SOLVED), (5, FAILED)) is None


# One solve never counts twice


def test_solve_and_then_done():
    solved = [(0, FAILED), (4, SOLVED)]
    assert due(*solved, (4, 1, DONE)) == due(*solved)
    # Our data can be a day old, or the page was left open: a much later click for the same solve.
    assert due(*solved, (9, DONE)) == due(*solved)


def test_done_and_then_solve():
    # Clicked first, solved an hour later: still the first review, so 7 days after the solve.
    assert due((0, FAILED), (4, DONE), (4, 1, SOLVED)) == pytest.approx(11 + 1 / 24)


def test_double_click_and_repeated_solutions():
    assert due((0, FAILED), (3, DONE), (3, DONE)) == 10
    several = due((0, FAILED), (4, SOLVED), (4, 1, SOLVED), (4, 2, SOLVED))
    assert several == pytest.approx(11 + 2 / 24)


def test_failing_and_solving_in_one_sitting_is_a_restart():
    assert due((0, FAILED), (3, DONE), (10, FAILED), (10, 2, SOLVED)) == pytest.approx(13 + 2 / 24)


def test_failing_on_different_days_keeps_a_problem_on_the_list():
    assert due((0, FAILED), (5, FAILED), (5, 2, SOLVED)) == pytest.approx(8 + 2 / 24)


def test_order_of_the_events_does_not_matter():
    assert due((3, DONE), (0, FAILED)) == 10
