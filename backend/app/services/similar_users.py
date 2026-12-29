"""Cosine similarity between users, shared by the evaluation in /ml and by the app.

A row is a user, a column is a problem, and a filled cell means "tried it". Most cells are empty, so
the tables are sparse: only the filled cells use memory.
"""

import numpy as np
from scipy import sparse


def normalize(tried: sparse.csr_matrix) -> sparse.csr_matrix:
    """Divide each row by the square root of its number of problems.

    Then the product of two rows is their cosine similarity:
    problems in common / sqrt(problems of A x problems of B).
    """
    lengths = np.sqrt(np.maximum(tried.getnnz(axis=1), 1))
    return sparse.csr_matrix(sparse.diags((1 / lengths).astype(np.float32)) @ tried)


def closest_users(
    users: sparse.csr_matrix, everybody: sparse.csr_matrix, own_rows: list, neighbors: int
) -> sparse.csr_matrix:
    """For each of the given users, the similarity to their closest users. All others are 0.

    Both tables must be normalized. `own_rows` says which row of `everybody` is the user, because
    nobody is their own neighbor. None means that the user is not in the table.
    """
    similarity = (users @ everybody.T).toarray()
    for row, own_row in enumerate(own_rows):
        if own_row is not None:
            similarity[row, own_row] = 0
    neighbors = min(neighbors, everybody.shape[0] - 1)
    others = np.argsort(-similarity, axis=1, kind="stable")[:, neighbors:]
    np.put_along_axis(similarity, others, 0, axis=1)
    return sparse.csr_matrix(similarity)


def top_columns(scores: np.ndarray, allowed: np.ndarray, count: int) -> np.ndarray:
    """The best allowed problems for one user. With equal scores, the first column wins."""
    columns = np.flatnonzero(allowed)
    return columns[np.argsort(-scores[columns], kind="stable")[:count]]
