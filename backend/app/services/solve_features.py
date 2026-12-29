"""Features of the solve model: what was known just before a user tried a problem.

Every number uses only things that happened BEFORE the given time. The banned topic score from
app/services/topics.py is not used: tag_result below never falls back to a later rating.
"""

import numpy as np

from app.services.history import DAY, History

FEATURES = [
    "rating_difference",
    "problem_rating",
    "user_rating",
    "rated_contests",  # new accounts show ratings that are too low
    "problems_tried",
    "solve_rate",
    "solve_rate_90_days",
    "tag_result",
    "tag_experience",
    "problem_popularity",
    "problem_solve_rate",
]
PROBLEM_COLUMNS = slice(-2, None)  # the last two


def solve_features(
    history: History, user: np.ndarray, problem: np.ndarray, time: np.ndarray, rating: np.ndarray
) -> np.ndarray:
    """One row of features for each user, problem, moment and rating at that moment."""
    table = user_features(history, user, problem, time, rating)
    table[:, PROBLEM_COLUMNS] = problem_features(history, problem, time)
    return table


def user_features(
    history: History, user: np.ndarray, problem: np.ndarray, time: np.ndarray, rating: np.ndarray
) -> np.ndarray:
    """Everything except the last two columns, which need the history of all sampled users."""
    table = np.zeros((len(user), len(FEATURES)), dtype=np.float32)
    column = {name: table[:, i] for i, name in enumerate(FEATURES)}
    column["problem_rating"][:] = history.problem_rating[problem]
    column["user_rating"][:] = rating
    column["rating_difference"][:] = history.problem_rating[problem] - rating

    order = np.argsort(user, kind="stable")
    borders = np.searchsorted(user[order], np.arange(history.user_count + 1))
    for u in range(history.user_count):
        rows = order[borders[u] : borders[u + 1]]
        if len(rows):
            add_user_features(history, u, rows, problem[rows], time[rows], column)
    return table


def add_user_features(history, u, rows, problem, time, column) -> None:
    pairs = history.pairs_of(u)
    tried_at = history.tried_at[pairs]
    solved_at = np.sort(history.solved_at[pairs])
    # In a sorted list, searchsorted gives the number of entries before a moment.
    tried = np.searchsorted(tried_at, time)
    solved = np.searchsorted(solved_at, time)
    tried_recently = tried - np.searchsorted(tried_at, time - 90 * DAY)
    solved_recently = solved - np.searchsorted(solved_at, time - 90 * DAY)
    column["problems_tried"][rows] = np.log1p(tried)
    # + 1 and + 2: with no data the rate is 0.5, and a few problems cannot make it extreme.
    column["solve_rate"][rows] = (solved + 1) / (tried + 2)
    column["solve_rate_90_days"][rows] = (solved_recently + 1) / (tried_recently + 2)
    contests = np.searchsorted(history.change_time[history.changes_of(u)], time)
    column["rated_contests"][rows] = np.log1p(contests)
    result, experience = tag_features(history, pairs, problem, time)
    column["tag_result"][rows] = result
    column["tag_experience"][rows] = experience


def tag_features(history, pairs: slice, problem, time) -> tuple[np.ndarray, np.ndarray]:
    """How well did the user do before on the tags of this problem, compared with expected?

    For one tag: (problems solved - solves expected by the Elo formula) / (problems tried + 5).
    For the problem: the average over its tags.
    """
    past_rating = history.rating_then[pairs]
    past_problem = history.problem[pairs]
    problem_rating = history.problem_rating[past_problem]
    known = ~np.isnan(past_rating) & ~np.isnan(problem_rating)  # no rating, no expectation
    past_problem = past_problem[known]
    tried_at = history.tried_at[pairs][known]
    solved_at = history.solved_at[pairs][known]
    expected = 1 / (1 + 10 ** ((problem_rating[known] - past_rating[known]) / 400))

    result = np.zeros(len(problem))
    experience = np.zeros(len(problem))
    row_tags = history.has_tag[problem]
    past_tags = history.has_tag[past_problem]
    for tag in np.flatnonzero(row_tags.any(axis=0) & past_tags.any(axis=0)):
        rows, past = row_tags[:, tag], past_tags[:, tag]
        expected_so_far = np.concatenate([[0], np.cumsum(expected[past])])
        tried = np.searchsorted(tried_at[past], time[rows])
        solved = np.searchsorted(np.sort(solved_at[past]), time[rows])
        result[rows] += (solved - expected_so_far[tried]) / (tried + 5)
        experience[rows] += np.log1p(tried)
    tag_count = np.maximum(row_tags.sum(axis=1), 1)
    return result / tag_count, experience / tag_count


def problem_features(history, problem, time) -> np.ndarray:
    """How many sampled users tried and solved the problem before the start of that month?"""
    table = np.zeros((len(problem), 2), dtype=np.float32)
    months = time.astype("datetime64[s]").astype("datetime64[M]")
    size = len(history.problem_ids)
    for month in np.unique(months):
        start = month.astype("datetime64[s]").astype(np.int64)
        tried = np.bincount(history.problem[history.tried_at < start], minlength=size)
        solved = np.bincount(history.problem[history.solved_at < start], minlength=size)
        rows = months == month
        table[rows, 0] = np.log1p(tried[problem[rows]])
        table[rows, 1] = (solved[problem[rows]] + 1) / (tried[problem[rows]] + 2)
    return table
