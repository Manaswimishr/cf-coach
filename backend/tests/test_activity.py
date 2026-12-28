from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.services.activity import Streaks, count_by_local_day, find_streaks, heatmap_start

TODAY = date(2026, 3, 10)


def march(*days):
    return [date(2026, 3, day) for day in days]


@pytest.mark.parametrize(
    ("days", "current", "longest"),
    [
        ([], 0, 0),
        (march(10), 1, 1),
        (march(8, 9, 10), 3, 3),
        (march(8, 9), 2, 2),  # nothing yet today: the streak is still alive
        (march(7, 8), 0, 2),  # yesterday was missed: it is over
        (march(1, 2, 3, 4, 9, 10), 2, 4),
        (march(10, 9, 9, 10), 2, 2),  # order and repeated days do not matter
    ],
)
def test_streaks(days, current, longest):
    assert find_streaks(days, TODAY) == Streaks(current, longest)


def test_streak_continues_over_a_leap_day_and_a_new_year():
    leap = [date(2024, 2, 28), date(2024, 2, 29), date(2024, 3, 1)]
    new_year = [date(2025, 12, 31), date(2026, 1, 1)]
    assert find_streaks(leap + new_year, TODAY).longest == 3


def test_the_same_moment_can_be_a_different_day():
    time = datetime(2026, 3, 9, 20, 0, tzinfo=UTC)
    assert count_by_local_day([time, time], ZoneInfo("Asia/Kolkata")) == {date(2026, 3, 10): 2}
    assert count_by_local_day([time], ZoneInfo("UTC")) == {date(2026, 3, 9): 1}


def test_summer_time_is_respected():
    # New York is UTC-5 in winter and UTC-4 in summer, so 04:30 UTC falls on different days.
    zone = ZoneInfo("America/New_York")
    winter = datetime(2026, 1, 10, 4, 30, tzinfo=UTC)
    summer = datetime(2026, 7, 10, 4, 30, tzinfo=UTC)
    assert set(count_by_local_day([winter, summer], zone)) == {date(2026, 1, 9), date(2026, 7, 10)}


@pytest.mark.parametrize("today", march(9, 10, 15))  # a Monday, a Tuesday and a Sunday
def test_heatmap_starts_on_a_monday_and_has_53_columns(today):
    start = heatmap_start(today)
    assert start.weekday() == 0
    assert (today - start).days // 7 == 52
