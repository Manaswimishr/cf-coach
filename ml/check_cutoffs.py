"""Shows how weak/strong labels are spread at different cutoffs, to help choose one.

    python ml/check_cutoffs.py

Reads only sampled users and only submissions from before the test period. Scores use only what
was known on VALIDATION_START. Prints totals, never handles. Changes nothing.
"""

import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean, median, quantiles

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db import get_engine  # noqa: E402
from app.models import RatingChange, User  # noqa: E402
from app.services.profile import load_attempts  # noqa: E402
from app.services.topics import (  # noqa: E402
    NOT_AN_ATTEMPT,
    Attempt,
    summarize_problems,
    topic_stats,
)
from periods import TEST_END, VALIDATION_END, VALIDATION_START  # noqa: E402

CUTOFFS = [0.03, 0.05, 0.075, 0.10, 0.15]
# Possible starts of a period that ends at VALIDATION_END: 4 and 8 weeks long
WINDOW_STARTS = [VALIDATION_START, VALIDATION_END - timedelta(weeks=8)]
# Codeforces rates a problem some days after its contest, so very new problems have no rating yet.
MIN_PROBLEM_AGE = timedelta(days=14)

Scores = dict[str, float]  # tag -> score


def rating_before(session: Session, user_id: int, before: datetime) -> int | None:
    return session.scalar(
        select(RatingChange.new_rating)
        .where(RatingChange.user_id == user_id, RatingChange.updated_at < before)
        .order_by(RatingChange.updated_at.desc())
        .limit(1)
    )


def scores_at(attempts: list[Attempt], rating: int, moment: datetime) -> Scores:
    """Topic scores as they were at that moment."""
    history = [attempt for attempt in attempts if attempt.created_at < moment]
    topics = topic_stats(summarize_problems(history), rating)
    return {topic.tag: topic.score for topic in topics if topic.score is not None}


def first_attempts(attempts: list[Attempt]) -> dict[int, Attempt]:
    """The first real attempt on each problem."""
    first: dict[int, Attempt] = {}
    for attempt in attempts:
        if attempt.verdict not in NOT_AN_ATTEMPT:
            first.setdefault(attempt.problem_id, attempt)
    return first


def percent(part: int, total: int) -> str:
    return f"{100 * part / total:.0f}%" if total else "-"


def group_of(rating: int) -> str:
    for name, limit in [("<1200", 1200), ("1200-1599", 1600), ("1600-1999", 2000)]:
        if rating < limit:
            return name
    return "2000+"


def print_scores(users: list[tuple[int, Scores]]) -> None:
    scores = [score for _, user_scores in users for score in user_scores.values()]
    if len(scores) < 2:
        print("Not enough scored topics.")
        return
    cuts = quantiles(scores, n=20)  # 5%, 10%, ... 95%
    print(f"\n[2] ALL SCORES  topics {len(scores)}  mean {mean(scores):+.3f}")
    names = {"5%": 0, "25%": 4, "50%": 9, "75%": 14, "95%": 18}
    print("  " + "  ".join(f"{name} {cuts[i]:+.3f}" for name, i in names.items()))

    print("\n[3] LABELS AT EACH CUTOFF")
    print("  cutoff   weak  average  strong | weak topics per user: median   none  3 or more")
    for cutoff in CUTOFFS:
        weak = sum(score <= -cutoff for score in scores)
        strong = sum(score >= cutoff for score in scores)
        per_user = [sum(s <= -cutoff for s in user_scores.values()) for _, user_scores in users]
        print(
            f"  {cutoff:<7}{percent(weak, len(scores)):>6}"
            f"{percent(len(scores) - weak - strong, len(scores)):>9}"
            f"{percent(strong, len(scores)):>8} |{median(per_user):>29g}"
            f"{percent(per_user.count(0), len(users)):>7}"
            f"{percent(sum(n >= 3 for n in per_user), len(users)):>11}"
        )

    print("\n[4] WEAK / STRONG BY USER RATING")
    print("  rating      users" + "".join(f"{cutoff:>12}" for cutoff in CUTOFFS))
    for group in ["<1200", "1200-1599", "1600-1999", "2000+"]:
        members = [user_scores for rating, user_scores in users if group_of(rating) == group]
        group_scores = [score for user_scores in members for score in user_scores.values()]
        cells = [
            percent(sum(s <= -c for s in group_scores), len(group_scores))
            + "/"
            + percent(sum(s >= c for s in group_scores), len(group_scores))
            for c in CUTOFFS
        ]
        print(f"  {group:<11}{len(members):>6}" + "".join(f"{cell:>12}" for cell in cells))

    print("\n[5] ALTERNATIVE: ALWAYS TAKE A USER'S 3 LOWEST TOPICS")
    third = [sorted(user_scores.values())[2] for _, user_scores in users if len(user_scores) >= 3]
    if len(third) >= 2:
        low, middle, high = quantiles(third, n=4)
        print(f"  score of the 3rd lowest topic: 25% {low:+.3f}  50% {middle:+.3f}  75% {high:+.3f}")
        print(f"  users whose 3 lowest are all below 0: {percent(sum(s < 0 for s in third), len(third))}")

    by_tag = defaultdict(list)
    for _, user_scores in users:
        for tag, score in user_scores.items():
            by_tag[tag].append(score)
    # Tags of only a few users say little. (Fewer are required when there are few users.)
    enough = min(100, len(users) / 2)
    medians = sorted((median(s), tag) for tag, s in by_tag.items() if len(s) >= enough)
    print("\n[6] MEDIAN SCORE BY TAG (is a tag low for everybody?)")
    print("  lowest:  " + ", ".join(f"{tag} {score:+.2f}" for score, tag in medians[:6]))
    print("  highest: " + ", ".join(f"{tag} {score:+.2f}" for score, tag in medians[:-7:-1]))


def print_windows(
    first_seen: dict[int, datetime], recent: list[list[Attempt]], user_count: int
) -> None:
    """How many users later tried an older problem that was new to them? Only they can be a hit."""
    print("\n[7] USERS WHO TRIED AN OLDER RATED PROBLEM FOR THE FIRST TIME")
    for start in WINDOW_STARTS:
        counts = [
            sum(
                attempt.created_at >= start
                and attempt.problem_rating is not None
                and first_seen[attempt.problem_id] < start - MIN_PROBLEM_AGE
                for attempt in attempts
            )
            for attempts in recent
        ]
        active = [count for count in counts if count > 0]
        print(
            f"  {start:%d %b} to {VALIDATION_END:%d %b}: {len(active)} users "
            f"({percent(len(active), user_count)}), "
            f"median {median(active) if active else 0:g} such problems each"
        )


def main() -> None:
    first_seen: dict[int, datetime] = {}  # problem -> first attempt by any sampled user
    recent: list[list[Attempt]] = []  # for each user: first attempts since the earliest window
    users: list[tuple[int, Scores]] = []  # rating and topic scores
    unrated = 0

    with Session(get_engine()) as session:
        statuses = session.execute(
            select(User.fetch_status, func.count())
            .where(User.source == "sampled")
            .group_by(User.fetch_status)
        ).all()
        sampled = (User.source == "sampled", User.fetch_status == "done")
        user_ids = session.scalars(select(User.id).where(*sampled).order_by(User.id)).all()
        first_fetch = session.scalar(select(func.min(User.fetched_at)).where(*sampled))

        for number, user_id in enumerate(user_ids, start=1):
            attempts = load_attempts(session, user_id, before=VALIDATION_END)
            first = first_attempts(attempts)
            for problem_id, attempt in first.items():
                earliest = first_seen.get(problem_id, attempt.created_at)
                first_seen[problem_id] = min(earliest, attempt.created_at)
            recent.append([a for a in first.values() if a.created_at >= min(WINDOW_STARTS)])

            rating = rating_before(session, user_id, VALIDATION_START)
            if rating is None:
                unrated += 1
            else:
                users.append((rating, scores_at(attempts, rating, VALIDATION_START)))
            if number % 200 == 0:
                print(f"  {number}/{len(user_ids)} users", file=sys.stderr)

    print("===== COPY FROM HERE =====")
    print("[1] DATA  " + ", ".join(f"{count} {status}" for status, count in statuses))
    if first_fetch is not None:
        complete = "yes" if first_fetch >= TEST_END else "NO"
        print(f"  first user fetched {first_fetch:%Y-%m-%d %H:%M} UTC, complete to test end: {complete}")
    print(f"  scores as of {VALIDATION_START:%d %b %Y}: {len(users)} rated users, {unrated} unrated then")
    scored = [(rating, scores) for rating, scores in users if scores]
    print(f"  users with at least one scored topic: {len(scored)}")
    print_scores(scored)
    print_windows(first_seen, recent, len(recent))
    print("===== TO HERE =====")


if __name__ == "__main__":
    main()
