"""The solve model: IF a user tries this problem, will they solve it within 7 days?"""

from dataclasses import dataclass
from itertools import product

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from app.services.history import DAY, History
from app.services.recommender import MIN_PROBLEM_AGE
from app.services.solve_features import solve_features

SEED = 42
DAYS_TO_SOLVE = 7
TRAINING_DAYS = 2 * 365

DIFFERENCE_ONLY = "rating difference only"
LOGISTIC = "logistic regression"
XGBOOST_SETTINGS = [
    {"n_estimators": trees, "max_depth": depth, "min_child_weight": weight}
    for depth, trees, weight in product([4, 6], [200, 400], [1, 50])
]


@dataclass
class Rows:
    """First tries that look like a recommendation: a rated user and an older rated problem."""

    user: np.ndarray
    time: np.ndarray
    features: np.ndarray
    solved: np.ndarray  # within 7 days

    def between(self, start: int, end: int) -> "Rows":
        """Tries from this period whose 7 days are over before the period ends."""
        chosen = (self.time >= start) & (self.time < end - DAYS_TO_SOLVE * DAY)
        return Rows(
            self.user[chosen], self.time[chosen], self.features[chosen], self.solved[chosen]
        )


def solve_rows(history: History, start: int, end: int) -> Rows:
    problem, time = history.problem, history.tried_at
    age = time - history.first_seen[problem]
    chosen = (
        (time >= start)
        & (time < end)
        & (age >= MIN_PROBLEM_AGE.total_seconds())
        & history.listed[problem]
        & ~np.isnan(history.problem_rating[problem])
        & ~np.isnan(history.rating_then)
    )
    user, problem, time = history.user[chosen], problem[chosen], time[chosen]
    return Rows(
        user=user,
        time=time,
        features=solve_features(history, user, problem, time, history.rating_then[chosen]),
        solved=history.solved_at[chosen] - time <= DAYS_TO_SOLVE * DAY,
    )


class SolveModel:
    def __init__(self, name: str, settings: dict | None = None):
        self.name = name
        self.columns = [0] if name == DIFFERENCE_ONLY else slice(None)
        if settings is None:
            self.model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
        else:
            self.model = XGBClassifier(
                **settings, learning_rate=0.1, subsample=0.8, tree_method="hist", random_state=SEED
            )

    def fit(self, rows: Rows) -> "SolveModel":
        self.model.fit(rows.features[:, self.columns], rows.solved)
        return self

    def predict(self, features: np.ndarray) -> np.ndarray:
        return self.model.predict_proba(features[:, self.columns])[:, 1]


def auc_with_margins(
    rows: Rows, predictions: dict[str, np.ndarray], compare_with: str, repeats: int = 200
) -> dict[str, tuple[float, float, float, float]]:
    """For each model: AUC, its margin, difference from another model, margin of the difference.

    The margins come from drawing the USERS again and again with replacement (bootstrap). Drawing
    single rows would give margins that are too small, because rows of one user are alike.
    """
    random = np.random.default_rng(SEED)
    order = np.argsort(rows.user, kind="stable")
    rows_of_user = np.split(order, np.unique(rows.user[order], return_index=True)[1][1:])
    drawn = {name: [] for name in predictions}
    for _ in range(repeats):
        picks = random.integers(len(rows_of_user), size=len(rows_of_user))
        sample = np.concatenate([rows_of_user[i] for i in picks])
        if rows.solved[sample].min() == rows.solved[sample].max():
            continue  # AUC needs both solved and unsolved rows
        for name, values in predictions.items():
            drawn[name].append(roc_auc_score(rows.solved[sample], values[sample]))
    result = {}
    base = roc_auc_score(rows.solved, predictions[compare_with])
    for name, values in predictions.items():
        auc = roc_auc_score(rows.solved, values)
        differences = np.array(drawn[name]) - np.array(drawn[compare_with])
        result[name] = (
            auc, 1.96 * np.std(drawn[name]), auc - base, 1.96 * np.std(differences)
        )  # fmt: skip
    return result
