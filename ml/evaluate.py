"""Compares the baseline recommender with simpler methods.

    python ml/evaluate.py

For each user we recommend 10 problems, using only what was known when the period started. It is a
hit if the user then attempted at least one of them during the period. Prints totals, never
handles. Changes nothing.

    python ml/evaluate.py --final-test

DO NOT use --final-test before the final comparison at the end of Phase 4. Without it, nothing from
the test period is read.
"""

import argparse
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from math import comb, sqrt
from pathlib import Path
from statistics import mean, stdev

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db import get_engine  # noqa: E402
from app.models import User  # noqa: E402
from app.services.profile import load_attempts, rating_before  # noqa: E402
from app.services.recommender import (  # noqa: E402
    RECOMMENDATIONS,
    Candidate,
    load_candidates,
    problems_in_range,
    recommend,
)
from app.services.topics import first_attempts, summarize_problems, topic_stats  # noqa: E402
from check_cutoffs import group_of, percent  # noqa: E402
from periods import TEST_END, TEST_START, VALIDATION_END, VALIDATION_START  # noqa: E402

RANGES = [(-100, 200), (0, 200), (0, 300)]  # around the user's rating
RANDOM = "random in range"
POPULAR = "most popular"
POPULAR_IN_RANGE = "popular in range"
BASELINE = "baseline"
METHODS_WITH_RANGE = [RANDOM, POPULAR_IN_RANGE, BASELINE]


@dataclass
class EvaluatedUser:
    rating: int  # when the period started
    focus_areas: set[str]
    attempted: set[int]  # problems attempted before the period
    tried: set[int]  # candidate problems attempted for the first time during the period


@dataclass
class Data:
    candidates: list[Candidate]
    users: list[EvaluatedUser]  # everybody who had a rating when the period started
    scored_tags: Counter[str]  # tag -> users with enough data for a score
    unrated: int


def load_data(session: Session, start: datetime, end: datetime) -> Data:
    candidates = load_candidates(session, start)
    candidate_ids = {candidate.problem_id for candidate in candidates}
    data = Data(candidates, [], Counter(), 0)
    user_ids = session.scalars(
        select(User.id)
        .where(User.source == "sampled", User.fetch_status == "done")
        .order_by(User.id)
    ).all()
    for number, user_id in enumerate(user_ids, start=1):
        if number % 200 == 0:
            print(f"  {number}/{len(user_ids)} users", file=sys.stderr)
        rating = rating_before(session, user_id, start)
        if rating is None:
            data.unrated += 1
            continue
        attempts = load_attempts(session, user_id, before=end)
        history = [attempt for attempt in attempts if attempt.created_at < start]
        # `rating` is the rating at the start, not today's, so the scores contain no future.
        topics = topic_stats(summarize_problems(history), rating)
        attempted = set(first_attempts(history))
        data.users.append(
            EvaluatedUser(
                rating=rating,
                focus_areas={topic.tag for topic in topics if topic.label == "focus"},
                attempted=attempted,
                tried=(set(first_attempts(attempts)) - attempted) & candidate_ids,
            )
        )
        data.scored_tags.update(topic.tag for topic in topics if topic.score is not None)
    return data


def random_hit_chance(problems: list[Candidate], tried: set[int]) -> float:
    """The exact chance that 10 randomly picked problems contain a hit.

    1 - (ways to pick only problems that were not tried) / (all ways to pick)
    """
    total = len(problems)
    picks = min(RECOMMENDATIONS, total)
    misses = sum(problem.problem_id not in tried for problem in problems)
    return 1 - comb(misses, picks) / comb(total, picks)


def is_hit(problems: list[Candidate], tried: set[int]) -> float:
    return float(any(problem.problem_id in tried for problem in problems))


def hits(
    method: str, rating_range: tuple[int, int], users: list[EvaluatedUser], candidates: list[Candidate]
) -> list[float]:
    """For each user: 1 for a hit, 0 for none. For the random method, the chance of a hit."""
    result = []
    for user in users:
        if method == RANDOM:
            problems = problems_in_range(candidates, user.attempted, user.rating, rating_range)
            result.append(random_hit_chance(problems, user.tried))
        elif method == POPULAR:
            new = (c for c in candidates if c.problem_id not in user.attempted)
            top = [problem for problem, _ in zip(new, range(RECOMMENDATIONS))]
            result.append(is_hit(top, user.tried))
        else:
            focus_areas = user.focus_areas if method == BASELINE else set()
            problems = recommend(candidates, user.attempted, user.rating, focus_areas, rating_range)
            result.append(is_hit(problems, user.tried))
    return result


def with_margin(values: list[float], sign: str = "") -> str:
    """The average in percent, with a 95% margin of error."""
    margin = 1.96 * stdev(values) / sqrt(len(values)) if len(values) > 1 else 0
    return f"{100 * mean(values):{sign}.1f}% ± {100 * margin:.1f}"


def range_name(rating_range: tuple[int, int]) -> str:
    return f"{rating_range[0]:+d} to {rating_range[1]:+d}".replace("+0 ", "0 ")


def print_users(data: Data, users: list[EvaluatedUser], start: datetime, end: datetime) -> None:
    rated = len(data.users)
    print(f"[1] USERS  period {start:%d %b %Y} to {end:%d %b %Y}")
    print(f"  {rated + data.unrated} sampled, {data.unrated} left out: no rating at the start")
    print(f"  {rated - len(users)} left out: tried no older problem that was new to them")
    print(f"  {len(users)} evaluated, {len(data.candidates)} candidate problems")


def choose_ranges(
    users: list[EvaluatedUser], candidates: list[Candidate]
) -> dict[str, tuple[int, int]]:
    """Try every range for every method and keep the best one for each."""
    print("\n[2] HIT RATE@10 FOR EACH RATING RANGE")
    print("  range           " + "".join(f"{method:>20}" for method in METHODS_WITH_RANGE))
    rates: dict[str, dict[tuple[int, int], float]] = {method: {} for method in METHODS_WITH_RANGE}
    for rating_range in RANGES:
        cells = []
        for method in METHODS_WITH_RANGE:
            values = hits(method, rating_range, users, candidates)
            rates[method][rating_range] = mean(values)
            cells.append(with_margin(values))
        print(f"  {range_name(rating_range):<16}" + "".join(f"{cell:>20}" for cell in cells))
    return {method: max(RANGES, key=rates[method].__getitem__) for method in METHODS_WITH_RANGE}


def print_comparison(
    users: list[EvaluatedUser], candidates: list[Candidate], ranges: dict[str, tuple[int, int]]
) -> None:
    results = {}
    print("\n[3] COMPARISON, EACH METHOD WITH ITS BEST RANGE")
    for method in [RANDOM, POPULAR, POPULAR_IN_RANGE, BASELINE]:
        rating_range = ranges.get(method)
        results[method] = hits(method, rating_range or RANGES[0], users, candidates)
        name = range_name(rating_range) if rating_range else "any rating"
        print(f"  {method:<18}{name:<14}{with_margin(results[method]):>15}")
    print("  Difference for the same users (real only if it is larger than its margin):")
    for method in [RANDOM, POPULAR, POPULAR_IN_RANGE]:
        difference = [ours - other for ours, other in zip(results[BASELINE], results[method])]
        print(f"  baseline - {method:<18}{with_margin(difference, '+'):>16}")

    print("\n[4] HIT RATE@10 BY USER RATING")
    print("  rating      users" + "".join(f"{method:>18}" for method in results))
    for group in ["<1200", "1200-1599", "1600-1999", "2000+"]:
        members = [i for i, user in enumerate(users) if group_of(user.rating) == group]
        cells = [with_margin([v[i] for i in members]) if members else "-" for v in results.values()]
        print(f"  {group:<11}{len(members):>6}" + "".join(f"{cell:>18}" for cell in cells))

    print("\n[5] HOW DIFFERENT ARE THE BASELINE AND POPULAR IN RANGE? (same range)")
    shared, short = [], 0
    for user in users:
        args = (candidates, user.attempted, user.rating)
        ours = recommend(*args, user.focus_areas, ranges[BASELINE])
        popular = recommend(*args, [], ranges[BASELINE])
        shared.append(len({p.problem_id for p in ours} & {p.problem_id for p in popular}))
        short += len(ours) < RECOMMENDATIONS
    print(f"  problems in both lists: {mean(shared):.1f} of 10 on average")
    print(f"  users with fewer than 10 recommendations: {short}")


def print_focus_areas(data: Data) -> None:
    users = [user for user in data.users if user.focus_areas]
    counts = Counter(tag for user in users for tag in user.focus_areas)
    sizes = Counter(len(user.focus_areas) for user in data.users)
    print(f"\n[6] FOCUS AREAS OF ALL {len(data.users)} RATED USERS")
    print("  focus areas per user: " + ", ".join(f"{n}: {sizes[n]} users" for n in range(4)))
    print("  tag                          users   of all users   of users with a score for it")
    for tag, count in sorted(counts.items(), key=lambda item: (-item[1], item[0])):
        print(
            f"  {tag:<26}{count:>8}{percent(count, len(data.users)):>15}"
            f"{percent(count, data.scored_tags[tag]):>31}"
        )


def users_who_can_be_hit(data: Data) -> list[EvaluatedUser]:
    """Users who tried no candidate problem are a miss for every method, so they say nothing."""
    return [user for user in data.users if user.tried]


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Evaluate the baseline recommender.")
    parser.add_argument(
        "--final-test", action="store_true", help="ONLY for the final comparison in Phase 4"
    )
    args = parser.parse_args(arguments)

    with Session(get_engine()) as session:
        data = load_data(session, VALIDATION_START, VALIDATION_END)
        users = users_who_can_be_hit(data)
        if not users:
            print("No user to evaluate. Is the full data collection done?")
            return
        print("===== COPY FROM HERE =====")
        print("VALIDATION")
        print_users(data, users, VALIDATION_START, VALIDATION_END)
        ranges = choose_ranges(users, data.candidates)
        print_comparison(users, data.candidates, ranges)
        print_focus_areas(data)

        if args.final_test:
            # The ranges stay as chosen on validation: choosing again here would be cheating.
            data = load_data(session, TEST_START, TEST_END)
            users = users_who_can_be_hit(data)
            print("\nTEST")
            print_users(data, users, TEST_START, TEST_END)
            print_comparison(users, data.candidates, ranges)
    print("===== TO HERE =====")


if __name__ == "__main__":
    main()
