"""The final comparison of Phase 4, with every setting fixed in advance.

    python ml/final_test.py

Rehearsal: runs on the VALIDATION period, so the hit rates must equal those of ml/train.py.
Nothing from the test period is read.

    python ml/final_test.py --final-test

The real test. Run it ONCE, after the settings below are approved. The result is saved in data/, and
running it again only shows the saved result. Do not change any setting afterwards.
"""

import argparse
import io
import sys
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy.orm import Session  # noqa: E402

from app.db import get_engine  # noqa: E402
from app.services.history import DAY, load_history  # noqa: E402
from periods import (  # noqa: E402
    ATTEMPT_TRAINING_START,
    TEST_END,
    TEST_START,
    VALIDATION_END,
    VALIDATION_START,
)
from ranking import (  # noqa: E402
    AttemptModel,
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
    SolveModel,
    auc_with_margins,
    solve_rows,
)
from train import (  # noqa: E402
    ATTEMPT,
    POPULAR,
    RECENT,
    SIMILAR,
    Results,
    print_calibration,
    print_ranking_comparison,
    progress,
    timestamp,
    training_rows,
)

RESULT_FILE = ROOT / "data" / "final_test_result.txt"

# Chosen on the validation period. FROZEN: do not change these after the final test.
FINAL_METHOD = SIMILAR
POPULAR_RANGE = (0, 200)
RECENT_RANGE, RECENT_WINDOW = (0, 300), 30
SIMILAR_RANGE, SIMILAR_NEIGHBORS, SIMILAR_WINDOW = (-100, 200), 50, 90
ATTEMPT_RANGE = (-100, 200)
XGBOOST = {"n_estimators": 200, "max_depth": 6, "min_child_weight": 50}


def compare(session: Session, earlier: datetime, start: datetime, end: datetime) -> None:
    """Measure everything from start to end. The attempt model learns from earlier to start."""
    history = load_history(session, end)
    earlier, start, end = timestamp(earlier), timestamp(start), timestamp(end)
    rows = solve_rows(history, earlier - TRAINING_DAYS * DAY, end)
    progress("data and features ready")

    training, measured = training_rows(rows, start), rows.between(start, end)
    solve_model = SolveModel("xgboost", XGBOOST).fit(training)
    predictions = {
        name: SolveModel(name).fit(training).predict(measured.features)
        for name in (DIFFERENCE_ONLY, LOGISTIC)
    }
    predictions["xgboost"] = solve_model.predict(measured.features)
    print(f"\n[A] AUC OF THE SOLVE MODEL   {len(measured.time)} rows, {measured.solved.mean():.0%} solved")
    for name, (auc, margin, difference, difference_margin) in auc_with_margins(
        measured, predictions, DIFFERENCE_ONLY
    ).items():
        print(f"  {name:<26}{auc:.3f} ± {margin:.3f}   {difference:+.3f} ± {difference_margin:.3f}")
    print_calibration(predictions["xgboost"], measured.solved)
    progress("solve model ready")

    def scores_at(snapshot):
        recent = recent_popularity(history, snapshot, RECENT_WINDOW)
        return recent, similar_user_scores(history, snapshot, SIMILAR_NEIGHBORS, SIMILAR_WINDOW)

    earlier_snapshot = take_snapshot(history, earlier, start)
    earlier_solve_model = SolveModel("xgboost", XGBOOST).fit(training_rows(rows, earlier))
    attempt_model = AttemptModel().fit(
        build_pool(
            history, earlier_snapshot, ATTEMPT_RANGE, *scores_at(earlier_snapshot), earlier_solve_model
        )
    )

    snapshot = take_snapshot(history, start, end)
    recent, similar = scores_at(snapshot)
    pool = build_pool(history, snapshot, ATTEMPT_RANGE, recent, similar, solve_model)
    progress("ranking ready")

    def simple_hits(scores, rating_range):
        return hits(snapshot, scores, allowed_table(snapshot, rating_range))

    results = Results()
    results.add(POPULAR, (POPULAR_RANGE,), simple_hits(snapshot.popularity, POPULAR_RANGE))
    results.add(RECENT, (RECENT_RANGE, RECENT_WINDOW), simple_hits(recent, RECENT_RANGE))
    results.add(
        SIMILAR,
        (SIMILAR_RANGE, SIMILAR_NEIGHBORS, SIMILAR_WINDOW),
        simple_hits(similar, SIMILAR_RANGE),
    )
    results.add(ATTEMPT, (ATTEMPT_RANGE,), attempt_model.hits(snapshot, pool))
    print(f"\n[B] RANKING  {len(snapshot.user)} users, {len(snapshot.problem)} candidate problems")
    print_ranking_comparison(snapshot, results)


def report(title: str, earlier: datetime, start: datetime, end: datetime) -> str:
    """The whole report as text."""
    output = io.StringIO()
    with redirect_stdout(output), Session(get_engine()) as session:
        print("===== COPY FROM HERE =====")
        print(f"{title}  {start:%d %b %Y} to {end:%d %b %Y}")
        print(f"  final method: {FINAL_METHOD}")
        compare(session, earlier, start, end)
        print("===== TO HERE =====")
    return output.getvalue()


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="The final comparison of Phase 4.")
    parser.add_argument("--final-test", action="store_true", help="read the test period, ONCE")
    if not parser.parse_args(arguments).final_test:
        print(
            report("REHEARSAL ON VALIDATION", ATTEMPT_TRAINING_START, VALIDATION_START, VALIDATION_END)
        )
        return

    if RESULT_FILE.exists():
        print("The final test was already run. This is the saved result:\n")
        print(RESULT_FILE.read_text(encoding="utf-8"))
        return
    # The attempt model learns from the validation period, which is over when the test starts.
    text = report("FINAL TEST", VALIDATION_START, TEST_START, TEST_END)
    RESULT_FILE.parent.mkdir(exist_ok=True)
    RESULT_FILE.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
