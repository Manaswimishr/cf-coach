"""Methods that choose 10 problems for each user, and the attempt model that combines them.

A user row and a candidate column describe one possible recommendation. Candidates are sorted by
popularity, so when two problems have the same score, the more popular one wins.
"""

from dataclasses import dataclass

import numpy as np
from scipy import sparse
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.services.recommender import (
    MAX_PROBLEM_RATING,
    MIN_PROBLEM_AGE,
    MIN_PROBLEM_RATING,
    RECOMMENDATIONS,
)
from app.services.topics import ProblemResult, topic_stats
from features import solve_features
from history import DAY, History
from solve_model import SolveModel

POOL_PER_LIST = 100
USERS_AT_ONCE = 500  # limits the memory for similarities

# Input groups of the attempt model. The ablation removes one group at a time.
GROUPS = {
    "popularity": ["popularity", "recent_popularity"],
    "similar users": ["similar_users"],
    "rating difference": ["rating_difference", "rating_difference_squared"],
    "focus area match": ["focus_area"],
    "solve probability": ["solve_probability"],
}


@dataclass
class Snapshot:
    """What was known at the cutoff, and which candidates the users tried in the period after it."""

    cutoff: int
    problem: np.ndarray  # one entry per candidate
    popularity: np.ndarray
    user: np.ndarray  # one entry per user
    rating: np.ndarray
    attempted: np.ndarray  # table of users and candidates: tried before the cutoff
    tried: np.ndarray  # table: tried for the first time in the period
    focus: np.ndarray  # table: the candidate belongs to a focus area
    difference: np.ndarray  # table: problem rating - user rating


def take_snapshot(history: History, cutoff: int, end: int) -> Snapshot:
    before = history.tried_at < cutoff
    popularity = np.bincount(history.problem[before], minlength=len(history.problem_ids))
    candidates = np.flatnonzero(
        history.listed
        & ~np.isnan(history.problem_rating)
        & (history.first_seen <= cutoff - MIN_PROBLEM_AGE.total_seconds())
    )
    candidates = candidates[np.argsort(-popularity[candidates], kind="stable")]

    ratings = np.full(history.user_count, np.nan)
    for u in range(history.user_count):
        changes = history.changes_of(u)
        earlier = np.searchsorted(history.change_time[changes], cutoff)
        if earlier:
            ratings[u] = history.change_rating[changes][earlier - 1]

    attempted = pair_table(history, before)[:, candidates].toarray()
    tried = pair_table(history, ~before & (history.tried_at < end))[:, candidates].toarray()
    # Users who tried no candidate are a miss for every method, so they say nothing.
    users = np.flatnonzero(~np.isnan(ratings) & tried.any(axis=1))
    rating = ratings[users]
    return Snapshot(
        cutoff=cutoff,
        problem=candidates,
        popularity=popularity[candidates],
        user=users,
        rating=rating,
        attempted=attempted[users],
        tried=tried[users],
        focus=focus_table(history, cutoff, users, rating, candidates),
        difference=history.problem_rating[candidates] - rating[:, None].astype(np.float32),
    )


def pair_table(history: History, chosen: np.ndarray, kind=bool) -> sparse.csr_matrix:
    """A table of users and problems. Only the filled cells use memory."""
    cells = (history.user[chosen], history.problem[chosen])
    shape = (history.user_count, len(history.problem_ids))
    return sparse.csr_matrix((np.ones(chosen.sum(), dtype=kind), cells), shape=shape)


def focus_table(history, cutoff, users, ratings, candidates) -> np.ndarray:
    """The same focus areas as on the profile page, as they were at the cutoff."""
    table = np.zeros((len(users), len(candidates)), dtype=bool)
    tags_of = [
        [history.tag_names[tag] for tag in np.flatnonzero(tags)] for tags in history.has_tag
    ]
    for row, (u, rating) in enumerate(zip(users, ratings)):
        pairs = history.pairs_of(u)
        results = [
            ProblemResult(
                problem_rating=None if np.isnan(problem_rating) else float(problem_rating),
                tags=tags_of[problem],
                user_rating=None if np.isnan(rating_then) else float(rating_then),
                solved_at=solved_at if solved_at < cutoff else None,
            )
            for problem, problem_rating, rating_then, tried_at, solved_at in zip(
                history.problem[pairs],
                history.problem_rating[history.problem[pairs]],
                history.rating_then[pairs],
                history.tried_at[pairs],
                history.solved_at[pairs],
            )
            if tried_at < cutoff
        ]
        focus = [topic.tag for topic in topic_stats(results, float(rating)) if topic.label == "focus"]
        columns = [history.tag_names.index(tag) for tag in focus]
        table[row] = history.has_tag[candidates][:, columns].any(axis=1)
    return table


# Scores: one number per user and candidate, higher is better


def recent_popularity(history: History, snapshot: Snapshot, days: int) -> np.ndarray:
    """How many sampled users tried each candidate for the first time in the last days?"""
    recent = (history.tried_at < snapshot.cutoff) & (
        history.tried_at >= snapshot.cutoff - days * DAY
    )
    counts = np.bincount(history.problem[recent], minlength=len(history.problem_ids))
    return counts[snapshot.problem]


def similar_user_scores(
    history: History, snapshot: Snapshot, neighbors: int, days: int | None
) -> np.ndarray:
    """Add up the similarity of the closest users who tried each candidate.

    Cosine similarity = problems in common / sqrt(problems of A x problems of B).
    With `days`, only what the similar users tried recently counts for the score.
    """
    before = history.tried_at < snapshot.cutoff
    everything = pair_table(history, before, np.float32)
    lengths = np.sqrt(np.maximum(everything.getnnz(axis=1), 1))
    normalized = sparse.csr_matrix(sparse.diags((1 / lengths).astype(np.float32)) @ everything)
    since = snapshot.cutoff - days * DAY if days else 0
    counted = pair_table(history, before & (history.tried_at >= since), np.float32)
    counted = counted[:, snapshot.problem]

    neighbors = min(neighbors, history.user_count - 1)
    parts = []
    for start in range(0, len(snapshot.user), USERS_AT_ONCE):
        users = snapshot.user[start : start + USERS_AT_ONCE]
        rows = np.arange(len(users))
        similarity = (normalized[users] @ normalized.T).toarray()
        similarity[rows, users] = 0  # nobody is their own neighbor
        others = np.argsort(-similarity, axis=1, kind="stable")[:, neighbors:]
        np.put_along_axis(similarity, others, 0, axis=1)  # keep only the closest users
        parts.append((sparse.csr_matrix(similarity) @ counted).toarray())
    return np.concatenate(parts)


# Choosing problems and counting hits


def allowed_table(snapshot: Snapshot, rating_range: tuple[int, int]) -> np.ndarray:
    """New problems in the rating range, with the same rule as problems_in_range in the app."""
    base = np.clip(snapshot.rating, MIN_PROBLEM_RATING, MAX_PROBLEM_RATING)[:, None]
    problem_rating = (snapshot.difference + snapshot.rating[:, None]).round()
    return (
        (problem_rating >= base + rating_range[0])
        & (problem_rating <= base + rating_range[1])
        & ~snapshot.attempted
    )


def top_columns(scores: np.ndarray, allowed: np.ndarray, count: int) -> np.ndarray:
    """The best allowed candidates for one user."""
    columns = np.flatnonzero(allowed)
    return columns[np.argsort(-scores[columns], kind="stable")[:count]]


def hits(snapshot: Snapshot, scores: np.ndarray, allowed: np.ndarray) -> list[float]:
    """1 for each user who tried one of their 10 problems, else 0."""
    scores = np.broadcast_to(scores, allowed.shape)
    return [
        float(snapshot.tried[u, top_columns(scores[u], allowed[u], RECOMMENDATIONS)].any())
        for u in range(len(snapshot.user))
    ]


# The attempt model


@dataclass
class Pool:
    """The best candidates of the three simple lists. The attempt model puts them in order."""

    row: np.ndarray  # row of the user in the snapshot
    column: np.ndarray  # column of the candidate in the snapshot
    inputs: dict[str, np.ndarray]
    tried: np.ndarray


def build_pool(
    history: History,
    snapshot: Snapshot,
    rating_range: tuple[int, int],
    recent: np.ndarray,
    similar: np.ndarray,
    solve_model: SolveModel,
) -> Pool:
    allowed = allowed_table(snapshot, rating_range)
    columns = [
        np.unique(
            np.concatenate(
                [
                    top_columns(scores, allowed[u], POOL_PER_LIST)
                    for scores in (snapshot.popularity, recent, similar[u])
                ]
            )
        )
        for u in range(len(snapshot.user))
    ]
    row = np.repeat(np.arange(len(columns)), [len(c) for c in columns])
    column = np.concatenate(columns)
    difference = snapshot.difference[row, column] / 100
    # A user with many problems has larger scores, so compare with the user's own best.
    best = np.maximum(similar.max(axis=1), 1e-9)
    features = solve_features(
        history,
        snapshot.user[row],
        snapshot.problem[column],
        np.full(len(row), snapshot.cutoff),
        snapshot.rating[row],
    )
    return Pool(
        row=row,
        column=column,
        inputs={
            "popularity": np.log1p(snapshot.popularity[column]),
            "recent_popularity": np.log1p(recent[column]),
            "similar_users": similar[row, column] / best[row],
            "rating_difference": difference,
            "rating_difference_squared": difference**2,
            "focus_area": snapshot.focus[row, column],
            "solve_probability": solve_model.predict(features),
        },
        tried=snapshot.tried[row, column],
    )


class AttemptModel:
    """Logistic regression: will the user try this candidate in the next 4 weeks?"""

    def __init__(self, without: str | None = None):
        self.inputs = [name for group in GROUPS if group != without for name in GROUPS[group]]
        self.model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))

    def table(self, pool: Pool) -> np.ndarray:
        return np.column_stack([pool.inputs[name] for name in self.inputs]).astype(np.float64)

    def fit(self, pool: Pool) -> "AttemptModel":
        self.model.fit(self.table(pool), pool.tried)
        return self

    def weights(self) -> dict[str, float]:
        return dict(zip(self.inputs, self.model[-1].coef_[0]))

    def hits(self, snapshot: Snapshot, pool: Pool, keep: np.ndarray | None = None) -> list[float]:
        """Hits of the 10 best problems. `keep` can leave out some of the pool."""
        scores = np.full(snapshot.tried.shape, -np.inf)
        scores[pool.row, pool.column] = self.model.decision_function(self.table(pool))
        allowed = np.zeros(snapshot.tried.shape, dtype=bool)
        keep = slice(None) if keep is None else keep
        allowed[pool.row[keep], pool.column[keep]] = True
        return hits(snapshot, scores, allowed)
