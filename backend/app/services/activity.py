"""Submission activity: which days, how long the streaks are, and which verdicts."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ONE_DAY = timedelta(days=1)


@dataclass
class Streaks:
    current: int
    longest: int


def count_by_local_day(times: Iterable[datetime], zone: ZoneInfo) -> Counter[date]:
    """Submissions per calendar day, as seen in the viewer's time zone."""
    return Counter(time.astimezone(zone).date() for time in times)


def find_streaks(days: Iterable[date], today: date) -> Streaks:
    """Count days in a row with at least one submission."""
    active = set(days)

    longest = 0
    length = 0
    previous = None
    for day in sorted(active):
        length = length + 1 if previous is not None and day - previous == ONE_DAY else 1
        longest = max(longest, length)
        previous = day

    # Today is not over yet, so a streak that reached yesterday is still alive.
    day = today if today in active else today - ONE_DAY
    current = 0
    while day in active:
        current += 1
        day -= ONE_DAY
    return Streaks(current, longest)


def heatmap_start(today: date) -> date:
    """The Monday 52 weeks before this week, so the heatmap has 53 columns of full weeks."""
    this_monday = today - timedelta(days=today.weekday())
    return this_monday - timedelta(weeks=52)
