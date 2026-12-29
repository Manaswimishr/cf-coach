"""Topic statistics for the profile page and the baseline recommender.

NEVER use the score, or anything else from this file, as a training feature in Phase 4.
`difference_from_expected` falls back to the user's later rating when they were unrated at the time.
Seen from that moment, this is the future, so a model trained on it would be tested unfairly.

The recommender may use it, because it trains nothing and looks only back from one cutoff. An
evaluation must then pass the rating AT THE CUTOFF as `current_rating`, never today's rating.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from statistics import mean
from typing import Literal

# These say nothing about whether the solution was right, so they are not attempts.
# None means that the submission is still being judged.
NOT_AN_ATTEMPT = {"COMPILATION_ERROR", "SKIPPED", "TESTING", "SUBMITTED", None}

MIN_PROBLEMS = 5
MAX_FOCUS_AREAS = 3
MAX_STRENGTHS = 3

Label = Literal["focus", "strength", "other", "not_enough_data"]


@dataclass
class Attempt:
    problem_id: int  # already the canonical id, so twins count as one problem
    problem_rating: int | None
    tags: list[str]
    verdict: str | None
    created_at: datetime
    rating_at_submission: int | None


@dataclass
class ProblemResult:
    """Everything one user did on one problem."""

    problem_rating: int | None
    tags: list[str]
    user_rating: int | None  # at the first attempt
    solved_at: datetime | None = None
    wrong_attempts: int = 0  # before the first accepted solution


@dataclass
class TopicStats:
    tag: str
    attempted: int
    solved: int
    solve_rate: float
    average_solved_rating: float | None
    average_wrong_attempts: float | None  # over solved problems only
    score: float | None
    label: Label


def first_attempts(attempts: Iterable[Attempt]) -> dict[int, Attempt]:
    """The first real attempt on each problem. Attempts must be given oldest first."""
    first: dict[int, Attempt] = {}
    for attempt in attempts:
        if attempt.verdict not in NOT_AN_ATTEMPT:
            first.setdefault(attempt.problem_id, attempt)
    return first


def summarize_problems(attempts: Iterable[Attempt]) -> list[ProblemResult]:
    """Combine attempts, given oldest first, into one result per problem."""
    results: dict[int, ProblemResult] = {}
    for attempt in attempts:
        if attempt.verdict in NOT_AN_ATTEMPT:
            continue
        result = results.setdefault(
            attempt.problem_id,
            ProblemResult(attempt.problem_rating, attempt.tags, attempt.rating_at_submission),
        )
        if result.solved_at is not None:
            continue  # later submissions to a solved problem change nothing
        if attempt.verdict == "OK":
            result.solved_at = attempt.created_at
        else:
            result.wrong_attempts += 1
    return list(results.values())


def expected_solve_rate(problem_rating: int, user_rating: int) -> float:
    """The Elo formula: 50% when the ratings are equal, about 9% for a problem 400 above."""
    return 1 / (1 + 10 ** ((problem_rating - user_rating) / 400))


def difference_from_expected(result: ProblemResult, current_rating: int | None) -> float | None:
    """How much better (+) or worse (-) than expected the user did on one problem."""
    user_rating = result.user_rating if result.user_rating is not None else current_rating
    if result.problem_rating is None or user_rating is None:
        return None
    solved = 1 if result.solved_at is not None else 0
    return solved - expected_solve_rate(result.problem_rating, user_rating)


def topic_stats(results: list[ProblemResult], current_rating: int | None) -> list[TopicStats]:
    """Statistics for each tag, lowest score first. Tags without enough data come last."""
    all_diffs = [difference_from_expected(result, current_rating) for result in results]
    known_diffs = [diff for diff in all_diffs if diff is not None]
    # People retry until they solve, so most diffs are positive. Subtracting the user's own
    # average turns "better than expected" into "better than you usually do".
    average_diff = mean(known_diffs) if known_diffs else 0

    by_tag: dict[str, list[tuple[ProblemResult, float | None]]] = defaultdict(list)
    for result, diff in zip(results, all_diffs):
        for tag in result.tags:
            if not tag.startswith("*"):  # "*special" marks a contest type, not a topic
                by_tag[tag].append((result, diff))

    topics = []
    for tag, items in by_tag.items():
        solved = [result for result, _ in items if result.solved_at is not None]
        solved_ratings = [r.problem_rating for r in solved if r.problem_rating is not None]
        diffs = [diff for _, diff in items if diff is not None]

        score = None
        # Checking the rated problems is enough: there are never more of them than problems.
        if len(diffs) >= MIN_PROBLEMS:
            # The + 5 pulls topics with few problems towards 0.
            score = sum(diff - average_diff for diff in diffs) / (len(diffs) + 5)
            # Computers add decimals with tiny errors. Without rounding, a true 0 could become
            # -0.00000000000000001 and count as below 0.
            score = round(score, 6)

        topics.append(
            TopicStats(
                tag=tag,
                attempted=len(items),
                solved=len(solved),
                solve_rate=len(solved) / len(items),
                average_solved_rating=mean(solved_ratings) if solved_ratings else None,
                average_wrong_attempts=mean(r.wrong_attempts for r in solved) if solved else None,
                score=score,
                label="not_enough_data" if score is None else "other",
            )
        )
    topics.sort(key=lambda t: (t.score is None, t.score or 0, t.tag))
    label_topics(topics)
    return topics


def label_topics(topics: list[TopicStats]) -> None:
    """Mark up to 3 focus areas and up to 3 strengths. Topics must be sorted by score.

    There is no fixed cutoff: with -0.10, more than half of the sampled users had no weak topic.
    """
    scored = [topic for topic in topics if topic.score is not None]
    for topic in scored[:MAX_FOCUS_AREAS]:
        if topic.score < 0:
            topic.label = "focus"
    for topic in scored[-MAX_STRENGTHS:]:
        if topic.score > 0:
            topic.label = "strength"
