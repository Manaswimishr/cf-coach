"""The three lists of recommended problems in the app.

"For you" is the method that won the final test: what the 50 most similar sampled users
tried in the last 90 days, from 100 below to 200 above the user's rating. Do not change it.
"Focus areas" and "Stretch" use the same scores for other problems. They were never evaluated.
"""

import io
from dataclasses import dataclass, fields
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
from scipy import sparse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import REPO_ROOT
from app.models import Problem, RecommenderFiles, User
from app.services.history import History, load_history
from app.services.profile import load_attempts
from app.services.recommender import MAX_PROBLEM_RATING, MIN_PROBLEM_RATING, RECOMMENDATIONS
from app.services.similar_users import closest_users, top_columns
from app.services.solve_features import PROBLEM_COLUMNS, user_features
from app.services.solve_trees import SolveTrees
from app.services.topics import summarize_problems, topic_stats

DATA_FILE = REPO_ROOT / "data" / "recommender.npz"
MODEL_FILE = REPO_ROOT / "data" / "solve_model.json"

# Frozen before the final test (ml/final_test.py). A test checks that both places agree.
NEIGHBORS = 50
NEIGHBOR_DAYS = 90
FOR_YOU_RANGE = (-100, 200)
POPULAR_RANGE = (0, 200)

STRETCH_RANGE = (100, 300)
STARTER_RATINGS = (800, 1000)
MIN_TRIED = 10  # with fewer problems, "similar users" would be a guess

# Labels are shown, but they never filter or reorder a list.
SHOW_SOLVE_CHANCE = True


class RecommendationsNotBuilt(Exception):
    """The files made by ml/build_recommender.py are missing or belong to another database."""


@dataclass
class RecommenderData:
    """Everything about the sampled users that a recommendation needs.

    Rows of `tried` and `recent` are sampled users. Looked-up users are never in here.
    """

    cutoff: np.ndarray  # one number: the sample is complete until this second
    user_ids: np.ndarray
    problem_ids: np.ndarray  # columns of `tried`
    tried: sparse.csr_matrix  # all history, normalized
    candidate_ids: np.ndarray  # columns of `recent`, most popular first
    recent: sparse.csr_matrix  # candidates tried in the last 90 days
    popularity: np.ndarray
    problem_features: np.ndarray  # the two columns of the solve model about each candidate

    @property
    def until(self) -> date:
        return datetime.fromtimestamp(int(self.cutoff), UTC).date()

    def save(self, path: Path | io.BytesIO) -> None:
        arrays = {}
        for field in fields(self):
            value = getattr(self, field.name)
            if sparse.issparse(value):
                arrays[f"{field.name}_filled"] = value.data
                arrays[f"{field.name}_indices"] = value.indices
                arrays[f"{field.name}_indptr"] = value.indptr
                arrays[f"{field.name}_shape"] = value.shape
            else:
                arrays[field.name] = value
        np.savez_compressed(path, **arrays)

    @classmethod
    def load(cls, path: Path | io.BytesIO) -> "RecommenderData":
        with np.load(path) as file:
            values = {}
            for field in fields(cls):
                name = field.name
                if name in file:
                    values[name] = file[name]
                else:
                    parts = (file[f"{name}_filled"], file[f"{name}_indices"], file[f"{name}_indptr"])
                    values[name] = sparse.csr_matrix(parts, shape=tuple(file[f"{name}_shape"]))
        return cls(**values)


@dataclass
class Recommendation:
    problem: Problem
    reason: str
    solve_chance: str | None


@dataclass
class RecommendationList:
    problems: list[Recommendation]
    message: str | None = None  # why the list is empty


@dataclass
class Recommendations:
    data_until: date
    note: str | None  # when "For you" is not based on similar users
    for_you: RecommendationList
    focus_areas: RecommendationList
    stretch: RecommendationList


def recommend_for(
    session: Session, data: RecommenderData, model: SolveTrees, user: User, now: datetime
) -> Recommendations:
    history = load_history(session, now, [user.id])
    if not np.isin(data.candidate_ids, history.problem_ids).all():
        raise RecommendationsNotBuilt("The files belong to another database.")
    # Ratings and tags come from the database, because they are refreshed every day.
    candidate = np.searchsorted(history.problem_ids, data.candidate_ids)
    problem_rating = history.problem_rating[candidate]
    has_tag = history.has_tag[candidate]
    # Twins already count as the original problem here.
    new = ~np.isin(data.candidate_ids, history.problem_ids[history.problem])

    scores, tried_by, neighbor_count, note = data.popularity, None, 0, None
    if user.rating is None:
        note = "You have no rating yet, so this list has popular easy problems to start with."
        for_you_allowed = new & in_range(problem_rating, *STARTER_RATINGS)
    elif len(history.problem) < MIN_TRIED:
        note = (
            f"You have tried fewer than {MIN_TRIED} problems, so this list has popular problems "
            "at your level."
        )
        for_you_allowed = new & around(problem_rating, user.rating, POPULAR_RANGE)
    else:
        neighbors = find_neighbors(data, history, user.id)
        scores = (neighbors @ data.recent).toarray()[0]
        tried_by = ((neighbors > 0).astype(np.int32) @ data.recent).toarray()[0].astype(int)
        neighbor_count = neighbors.nnz
        for_you_allowed = new & around(problem_rating, user.rating, FOR_YOU_RANGE)

    focus_tags, focus_message = find_focus_tags(session, user)
    in_focus = has_tag[:, [history.tag_names.index(tag) for tag in focus_tags]].any(axis=1)

    # Focus areas and Stretch leave out what is already shown, so all lists are different.
    for_you = top_columns(scores, for_you_allowed, RECOMMENDATIONS)
    new[for_you] = False
    focus, stretch = for_you[:0], for_you[:0]
    if user.rating is not None:
        near = around(problem_rating, user.rating, FOR_YOU_RANGE)
        focus = top_columns(scores, new & near & in_focus, RECOMMENDATIONS)
        new[focus] = False
        above = around(problem_rating, user.rating, STRETCH_RANGE)
        stretch = top_columns(scores, new & above, RECOMMENDATIONS)

    shown = np.concatenate([for_you, focus, stretch])
    chances = [None] * len(shown)
    if SHOW_SOLVE_CHANCE and user.rating is not None and len(shown):
        chances = solve_chances(data, model, history, candidate, shown, user.rating, now)
    problems = load_problems(session, data.candidate_ids[shown])

    def as_list(columns: np.ndarray, message: str | None) -> RecommendationList:
        items = []
        for column in columns:
            place = int(np.flatnonzero(shown == column)[0])
            tags = [tag for tag in focus_tags if tag in problems[place].tags]
            count = 0 if tried_by is None else tried_by[column]
            items.append(
                Recommendation(
                    problem=problems[place],
                    reason=reason_for(count, neighbor_count, tags, user.rating is not None),
                    solve_chance=chances[place],
                )
            )
        return RecommendationList(items, None if items else message)

    return Recommendations(
        data_until=data.until,
        note=note,
        for_you=as_list(for_you, "You have already tried every problem in your range."),
        focus_areas=as_list(
            focus,
            focus_message
            or f"You have already tried, or can see in For you, every problem in your range about "
            f"{', '.join(focus_tags)}.",
        ),
        stretch=as_list(
            stretch,
            "Stretch problems appear after your first rated contest."
            if user.rating is None
            else "There are no new problems left 100 to 300 above your rating.",
        ),
    )


def in_range(problem_rating: np.ndarray, lowest: int, highest: int) -> np.ndarray:
    return (problem_rating >= lowest) & (problem_rating <= highest)


def around(problem_rating: np.ndarray, rating: int, rating_range: tuple[int, int]) -> np.ndarray:
    """The same rule as in the evaluation: no problem is easier than 800 or harder than 3500."""
    base = min(max(rating, MIN_PROBLEM_RATING), MAX_PROBLEM_RATING)
    return in_range(problem_rating, base + rating_range[0], base + rating_range[1])


def find_neighbors(data: RecommenderData, history: History, user_id: int) -> sparse.csr_matrix:
    """One row: the similarity of the user to their 50 closest sampled users, 0 for all others."""
    tried_ids = history.problem_ids[history.problem]
    columns = np.flatnonzero(np.isin(data.problem_ids, tried_ids))
    # Problems that no sampled user knows still count for the length, as in the evaluation.
    value = np.float32(1 / np.sqrt(len(tried_ids)))
    row = sparse.csr_matrix(
        (np.full(len(columns), value, dtype=np.float32), columns, [0, len(columns)]),
        shape=(1, len(data.problem_ids)),
    )
    own_row = np.flatnonzero(data.user_ids == user_id)  # empty for looked-up users
    return closest_users(row, data.tried, [own_row[0] if len(own_row) else None], NEIGHBORS)


def find_focus_tags(session: Session, user: User) -> tuple[list[str], str | None]:
    """The same focus areas as on the profile page. If there are none, also the reason."""
    if user.rating is None:
        return [], "Focus areas appear after your first rated contest."
    topics = topic_stats(summarize_problems(load_attempts(session, user.id)), user.rating)
    tags = [topic.tag for topic in topics if topic.label == "focus"]
    if tags:
        return tags, None
    if all(topic.score is None for topic in topics):
        return [], "No topic has 5 attempted problems with a rating yet, so there are no focus areas."
    return [], "None of your topics is below your own average, so you have no focus areas right now."


def reason_for(tried_by: int, neighbor_count: int, focus_tags: list[str], rated: bool) -> str:
    if tried_by:
        reason = f"Tried recently by {tried_by} of the {neighbor_count} users most similar to you."
    elif rated:
        reason = "Popular at this level."
    else:
        reason = "A popular problem for beginners."
    if focus_tags:
        reason += f" Focus area: {', '.join(focus_tags)}."
    return reason


def load_problems(session: Session, problem_ids: np.ndarray) -> list[Problem]:
    ids = problem_ids.tolist()
    found = {p.id: p for p in session.scalars(select(Problem).where(Problem.id.in_(ids)))}
    return [found[id_] for id_ in ids]


def solve_chances(data, model, history, candidate, shown, rating, now) -> list[str]:
    """If the user tries it, will they solve it within 7 days? In words, from the solve model."""
    count = len(shown)
    features = user_features(
        history,
        np.zeros(count, dtype=int),
        candidate[shown],
        np.full(count, int(now.timestamp())),
        np.full(count, rating),
    )
    features[:, PROBLEM_COLUMNS] = data.problem_features[shown]
    return [chance_in_words(chance) for chance in model.predict(features)]


def chance_in_words(chance: float) -> str:
    if chance >= 0.85:
        return "Very likely"
    if chance >= 0.70:
        return "Likely"
    return "Uncertain"  # one band for everything below 70%


_loaded: tuple[object, RecommenderData, SolveTrees] | None = None


def load_recommender(session: Session) -> tuple[RecommenderData, SolveTrees]:
    """The two files, kept in memory. After a rebuild they are read again, without a restart.

    They are in the data folder. Vercel has no such folder, so there they are in the database.
    """
    global _loaded
    on_disk = DATA_FILE.exists() and MODEL_FILE.exists()
    if on_disk:
        version = DATA_FILE.stat().st_mtime_ns
    else:
        version = session.scalar(select(RecommenderFiles.saved_at))
    if version is None:
        raise RecommendationsNotBuilt("The files do not exist.")
    if _loaded is None or _loaded[0] != version:
        if on_disk:
            data, model = DATA_FILE.read_bytes(), MODEL_FILE.read_bytes()
        else:
            row = session.scalars(select(RecommenderFiles)).one()
            data, model = row.data, row.model
        trees = SolveTrees(model)
        _loaded = (version, RecommenderData.load(io.BytesIO(data)), trees)
    return _loaded[1], _loaded[2]
