"""Prepares the files that the app needs for recommendations.

    python ml/build_recommender.py

Run it once after collecting data, and again after collecting new data. It reads sampled users only
and writes two files to data/. The method and all settings are the frozen ones of ml/final_test.py.
"""

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import numpy as np  # noqa: E402
from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db import get_engine  # noqa: E402
from app.models import User  # noqa: E402
from app.services import recommendations  # noqa: E402
from app.services.history import DAY, History, load_history  # noqa: E402
from app.services.recommendations import NEIGHBOR_DAYS, RecommenderData  # noqa: E402
from app.services.similar_users import normalize  # noqa: E402
from app.services.solve_features import problem_features  # noqa: E402
from final_test import XGBOOST  # noqa: E402
from ranking import find_candidates, pair_table  # noqa: E402
from solve_model import TRAINING_DAYS, SolveModel, solve_rows  # noqa: E402
from train import progress, timestamp, training_rows  # noqa: E402


def sample_complete_until(session: Session) -> datetime | None:
    """Midnight UTC before the first sampled user was fetched. Later data would be incomplete."""
    first_fetch = session.scalar(
        select(func.min(User.fetched_at)).where(
            User.source == "sampled", User.fetch_status == "done"
        )
    )
    if first_fetch is None:
        return None
    midnight = timestamp(first_fetch) // DAY * DAY
    return datetime.fromtimestamp(midnight, first_fetch.tzinfo)


def build_data(history: History, cutoff: int) -> RecommenderData:
    candidates, popularity = find_candidates(history, cutoff)
    before = history.tried_at < cutoff
    recent = before & (history.tried_at >= cutoff - NEIGHBOR_DAYS * DAY)
    return RecommenderData(
        cutoff=np.array(cutoff),
        user_ids=history.user_ids,
        problem_ids=history.problem_ids,
        tried=normalize(pair_table(history, before, np.float32)),
        candidate_ids=history.problem_ids[candidates],
        recent=pair_table(history, recent, np.float32)[:, candidates],
        popularity=popularity,
        problem_features=problem_features(history, candidates, np.full(len(candidates), cutoff)),
    )


def main() -> None:
    with Session(get_engine()) as session:
        end = sample_complete_until(session)
        if end is None:
            print("There are no collected users yet. Run scripts/collect_data.py first.")
            return
        history = load_history(session, end)
    progress("data read")
    cutoff = timestamp(end)
    data = build_data(history, cutoff)
    rows = training_rows(solve_rows(history, cutoff - TRAINING_DAYS * DAY, cutoff), cutoff)
    model = SolveModel("xgboost", XGBOOST).fit(rows).model
    progress("solve model trained")

    recommendations.DATA_FILE.parent.mkdir(exist_ok=True)
    model.get_booster().save_model(recommendations.MODEL_FILE)
    # The data file comes last, because the app reads both files again when this one changes.
    # Writing to another name first means that the app never sees a half-written file.
    unfinished = recommendations.DATA_FILE.with_name("recommender_unfinished.npz")
    data.save(unfinished)
    unfinished.replace(recommendations.DATA_FILE)
    size = recommendations.DATA_FILE.stat().st_size + recommendations.MODEL_FILE.stat().st_size
    print(f"Ready: {history.user_count} sampled users, {len(data.candidate_ids)} problems.")
    print(f"Data until {data.until}. Files: {size / 1e6:.0f} MB in data/.")


if __name__ == "__main__":
    main()
