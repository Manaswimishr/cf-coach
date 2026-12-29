"""Trains the Phase 4 models and compares them on the validation period.

    python ml/train.py

Prints two separate results: AUC of the solve model, and hit rate@10 of the ranking methods. Prints
totals, never handles. Changes nothing in the database.

This script cannot read the test period: it loads nothing from VALIDATION_END or later.
"""

import sys
from datetime import datetime
from pathlib import Path
from statistics import mean
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import numpy as np  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db import get_engine  # noqa: E402
from app.services.recommender import RECOMMENDATIONS  # noqa: E402
from check_cutoffs import group_of  # noqa: E402
from evaluate import RANGES, range_name, with_margin  # noqa: E402
from app.services.history import DAY, History, load_history  # noqa: E402
from periods import ATTEMPT_TRAINING_START, VALIDATION_END, VALIDATION_START  # noqa: E402
from ranking import (  # noqa: E402
    GROUPS,
    AttemptModel,
    Pool,
    Snapshot,
    allowed_table,
    build_pool,
    hits,
    recent_popularity,
    similar_user_scores,
    take_snapshot,
)
from solve_model import (  # noqa: E402
    DIFFERENCE_ONLY,
    LOGISTIC,
    TRAINING_DAYS,
    XGBOOST_SETTINGS,
    Rows,
    SolveModel,
    auc_with_margins,
    solve_rows,
)

RECENT_DAYS = [30, 60, 90]
NEIGHBORS = [50, 200]
NEIGHBOR_DAYS = [None, 90]  # None means all history
SUITABLE = (0.50, 0.85)  # solve probability that is neither too hard nor too easy

POPULAR = "popular in range"
RECENT = "recent popularity"
SIMILAR = "similar users"
ATTEMPT = "attempt model"
SUITABLE_ONLY = "attempt, 50-85% only"

STARTED = perf_counter()


def progress(text: str) -> None:
    print(f"  [{perf_counter() - STARTED:4.0f}s] {text}", file=sys.stderr)


def timestamp(moment: datetime) -> int:
    return int(moment.timestamp())


# Part A: solve model


def training_rows(rows: Rows, cutoff: int) -> Rows:
    """Two years of tries whose result was already known at the cutoff."""
    return rows.between(cutoff - TRAINING_DAYS * DAY, cutoff)


def compare_solve_models(rows: Rows, start: int, end: int) -> tuple[str, dict | None]:
    """Print the AUC results. Returns the name and settings of the best model."""
    training, validation = training_rows(rows, start), rows.between(start, end)
    print("\n[A1] SOLVE MODEL: solved within 7 days of the first try?")
    print(f"  training {len(training.time)} rows, {training.solved.mean():.0%} solved")
    print(
        f"  validation {len(validation.time)} rows, {validation.solved.mean():.0%} solved, "
        f"{len(np.unique(validation.user))} users"
    )

    predictions, settings = {}, {DIFFERENCE_ONLY: None, LOGISTIC: None}
    for name in (DIFFERENCE_ONLY, LOGISTIC):
        predictions[name] = SolveModel(name).fit(training).predict(validation.features)
    for number, setting in enumerate(XGBOOST_SETTINGS, start=1):
        name = (
            f"xgboost depth {setting['max_depth']}, {setting['n_estimators']} trees, "
            f"min weight {setting['min_child_weight']}"
        )
        settings[name] = setting
        predictions[name] = SolveModel(name, setting).fit(training).predict(validation.features)
        progress(f"XGBoost {number}/{len(XGBOOST_SETTINGS)}")

    results = auc_with_margins(validation, predictions, DIFFERENCE_ONLY)
    print("\n[A2] AUC ON VALIDATION   difference from rating difference only")
    for name, (auc, margin, difference, difference_margin) in results.items():
        print(f"  {name:<44}{auc:.3f} ± {margin:.3f}   {difference:+.3f} ± {difference_margin:.3f}")

    best = max(results, key=lambda name: results[name][0])
    versus_logistic = auc_with_margins(
        validation, {LOGISTIC: predictions[LOGISTIC], best: predictions[best]}, LOGISTIC
    )[best]
    print(f"  best: {best}")
    print(f"  best - logistic regression: {versus_logistic[2]:+.3f} ± {versus_logistic[3]:.3f}")
    print_calibration(predictions[best], validation.solved)
    return best, settings[best]


def print_calibration(predicted: np.ndarray, solved: np.ndarray) -> None:
    print("\n[A3] ARE THE PROBABILITIES RIGHT? (best model)")
    print("  predicted      rows   average predicted   really solved")
    for low, high in [(0, 0.3), (0.3, 0.5), (0.5, 0.7), (0.7, 0.85), (0.85, 1)]:
        rows = (predicted >= low) & ((predicted < high) | (high == 1))
        if rows.any():
            print(
                f"  {low:>4.0%} to {high:<5.0%}{rows.sum():>6}{predicted[rows].mean():>20.0%}"
                f"{solved[rows].mean():>16.0%}"
            )


# Part B: ranking


class Results:
    """The hits of every method with every setting. Keeps the best setting of each method."""

    def __init__(self):
        self.best: dict[str, tuple] = {}  # method -> (rate, settings, hits)

    def add(self, method: str, settings: tuple, values: list[float]) -> str:
        if method not in self.best or mean(values) > self.best[method][0]:
            self.best[method] = (mean(values), settings, values)
        return with_margin(values)

    def settings(self, method: str) -> tuple:
        return self.best[method][1]

    def hits(self, method: str) -> list[float]:
        return self.best[method][2]


def print_range_table(title: str, lines: dict[str, list[str]]) -> None:
    print(f"\n{title}")
    print(f"  {'':<34}" + "".join(f"{range_name(r):>16}" for r in RANGES))
    for name, cells in lines.items():
        print(f"  {name:<34}" + "".join(f"{cell:>16}" for cell in cells))


def compare_simple_methods(history: History, snapshot: Snapshot, results: Results) -> None:
    allowed = [allowed_table(snapshot, rating_range) for rating_range in RANGES]

    def try_ranges(method: str, scores: np.ndarray, *settings) -> list[str]:
        return [
            results.add(method, (rating_range, *settings), hits(snapshot, scores, table))
            for rating_range, table in zip(RANGES, allowed)
        ]

    lines = {POPULAR: try_ranges(POPULAR, snapshot.popularity)}
    for days in RECENT_DAYS:
        scores = recent_popularity(history, snapshot, days)
        lines[f"{RECENT}, {days} days"] = try_ranges(RECENT, scores, days)
    for neighbors in NEIGHBORS:
        for days in NEIGHBOR_DAYS:
            scores = similar_user_scores(history, snapshot, neighbors, days)
            name = f"{SIMILAR}, {neighbors}, {f'{days} days' if days else 'all history'}"
            lines[name] = try_ranges(SIMILAR, scores, neighbors, days)
            progress(name)
    print_range_table("[B1] HIT RATE@10 OF THE SIMPLE METHODS", lines)


def build_pools(
    history: History, snapshot: Snapshot, results: Results, solve_model: SolveModel
) -> dict[tuple[int, int], Pool]:
    """The pool for each rating range, with the best settings of the simple methods."""
    recent = recent_popularity(history, snapshot, results.settings(RECENT)[1])
    similar = similar_user_scores(history, snapshot, *results.settings(SIMILAR)[1:])
    return {r: build_pool(history, snapshot, r, recent, similar, solve_model) for r in RANGES}


def compare_attempt_models(
    snapshot: Snapshot, training: dict, validation: dict, results: Results
) -> None:
    lines = {ATTEMPT: [], SUITABLE_ONLY: []}
    for rating_range in RANGES:
        model, pool = AttemptModel().fit(training[rating_range]), validation[rating_range]
        settings = (rating_range,)
        lines[ATTEMPT].append(results.add(ATTEMPT, settings, model.hits(snapshot, pool)))
        chance = pool.inputs["solve_probability"]
        suitable = (chance >= SUITABLE[0]) & (chance <= SUITABLE[1])
        values = model.hits(snapshot, pool, keep=suitable)
        lines[SUITABLE_ONLY].append(results.add(SUITABLE_ONLY, settings, values))
    print_range_table("[B2] HIT RATE@10 OF THE ATTEMPT MODEL", lines)

    [rating_range] = results.settings(ATTEMPT)
    pool = validation[rating_range]
    size = len(snapshot.user)
    possible = len(np.unique(pool.row[pool.tried])) / size
    print(f"  range {range_name(rating_range)}: {len(pool.row) / size:.0f} problems per user in the pool,")
    print(f"  {possible:.0%} of users tried one of them (no order of the pool can do better)")
    chance = pool.inputs["solve_probability"]
    suitable = (chance >= SUITABLE[0]) & (chance <= SUITABLE[1])
    counts = np.bincount(pool.row[suitable], minlength=size)
    print(f"  users with fewer than 10 problems at 50-85%: {(counts < RECOMMENDATIONS).mean():.0%}")
    weights = AttemptModel().fit(training[rating_range]).weights()
    print("  weights: " + ", ".join(f"{name} {weight:+.2f}" for name, weight in weights.items()))


def setting_name(value: int | None) -> str:
    if value is None:
        return "all history"
    return f"{value} users" if value in NEIGHBORS else f"{value} days"


def print_ranking_comparison(snapshot: Snapshot, results: Results) -> None:
    print("\n[B3] COMPARISON, EACH METHOD WITH ITS BEST SETTINGS   difference from popular in range")
    for method in results.best:
        rating_range, *others = results.settings(method)
        values = results.hits(method)
        difference = [ours - base for ours, base in zip(values, results.hits(POPULAR))]
        text = ", ".join([range_name(rating_range), *map(setting_name, others)])
        print(f"  {method:<22}{text:<36}{with_margin(values):>13}{with_margin(difference, '+'):>17}")

    pairs = list(zip(results.hits(ATTEMPT), results.hits(SIMILAR)))
    difference = with_margin([ours - other for ours, other in pairs], "+")
    print(f"  attempt model - similar users, same users: {difference}")
    only_attempt = sum(ours > other for ours, other in pairs)
    only_similar = sum(ours < other for ours, other in pairs)
    print(f"  a hit only for the attempt model: {only_attempt} users, only for similar users: {only_similar}")

    print("\n[B4] HIT RATE@10 BY USER RATING")
    print("  rating      users" + "".join(f"{method:>22}" for method in results.best))
    for group in ["<1200", "1200-1599", "1600-1999", "2000+"]:
        members = [i for i, rating in enumerate(snapshot.rating) if group_of(rating) == group]
        cells = [
            with_margin([results.hits(method)[i] for i in members]) if members else "-"
            for method in results.best
        ]
        print(f"  {group:<11}{len(members):>6}" + "".join(f"{cell:>22}" for cell in cells))


def print_ablation(snapshot: Snapshot, training: Pool, validation: Pool, full: list[float]) -> None:
    """Remove one input group, train again, and see how much the hit rate changes."""
    print("\n[B5] ABLATION OF THE ATTEMPT MODEL   change compared with the full model")
    print(f"  {'full model':<30}{with_margin(full):>13}")
    for group in GROUPS:
        values = AttemptModel(without=group).fit(training).hits(snapshot, validation)
        change = [without - with_all for without, with_all in zip(values, full)]
        print(f"  without {group:<22}{with_margin(values):>13}{with_margin(change, '+'):>17}")
    print("  The pool stays the same. Only the order inside it changes.")


def main() -> None:
    earlier, start, end = map(
        timestamp, (ATTEMPT_TRAINING_START, VALIDATION_START, VALIDATION_END)
    )
    with Session(get_engine()) as session:
        history = load_history(session, VALIDATION_END)
    progress("data read")
    rows = solve_rows(history, earlier - TRAINING_DAYS * DAY, end)
    progress("features ready")

    print("===== COPY FROM HERE =====")
    print(f"VALIDATION  {VALIDATION_START:%d %b %Y} to {VALIDATION_END:%d %b %Y}")
    print(f"  {history.user_count} sampled users, {len(history.user)} users x problems")
    best, settings = compare_solve_models(rows, start, end)

    snapshot = take_snapshot(history, start, end)
    print(f"\n[B] RANKING  {len(snapshot.user)} users, {len(snapshot.problem)} candidate problems")
    results = Results()
    compare_simple_methods(history, snapshot, results)

    # The attempt model learns from the 4 weeks before validation. Its solve probabilities come
    # from a model that knows nothing from those 4 weeks.
    earlier_snapshot = take_snapshot(history, earlier, start)
    earlier_solve_model = SolveModel(best, settings).fit(training_rows(rows, earlier))
    training = build_pools(history, earlier_snapshot, results, earlier_solve_model)
    progress("attempt model: training data ready")
    solve_model = SolveModel(best, settings).fit(training_rows(rows, start))
    validation = build_pools(history, snapshot, results, solve_model)
    progress("attempt model: validation data ready")

    compare_attempt_models(snapshot, training, validation, results)
    print_ranking_comparison(snapshot, results)
    [rating_range] = results.settings(ATTEMPT)
    print_ablation(snapshot, training[rating_range], validation[rating_range], results.hits(ATTEMPT))
    print(f"\nTotal time: {(perf_counter() - STARTED) / 60:.1f} minutes")
    print("===== TO HERE =====")


if __name__ == "__main__":
    main()
