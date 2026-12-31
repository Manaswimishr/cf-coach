"""Brings the prepared recommendations from the computer with the collected data to the server.

The server never gets the full histories of the sampled users. It needs only the two files made by
ml/build_recommender.py, the problem list, and the ids and handles of the sampled users.

The danger is in the ids. recommender.npz names problems and users by the ids of the first database.
In the database of the server, the same numbers can belong to other problems and other people. So
ids are never copied: the import finds every problem by its contest and letter, and every user by
the handle, and then writes the ids of the server into the file.
"""

import io
import json
import zipfile
from pathlib import Path

import numpy as np
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models import Problem, RecommenderFiles, User
from app.services.bulk import insert_rows
from app.services.recommendations import RecommenderData

PROBLEM_FIELDS = ["contest_id", "index", "name", "rating", "tags", "solved_count", "in_problemset"]


def export_data(session: Session, data_file: Path, model_file: Path, target: Path) -> int:
    """Write everything the server needs into one zip file. Returns the number of users."""
    data = RecommenderData.load(data_file)
    problems = [
        {"id": p.id, "canonical_problem_id": p.canonical_problem_id}
        | {name: getattr(p, name) for name in PROBLEM_FIELDS}
        for p in session.scalars(select(Problem).order_by(Problem.id))
    ]
    wanted = set(data.user_ids.tolist())
    users = [
        {"id": user.id, "handle": user.handle, "band": user.band}
        for user in session.scalars(select(User).where(User.source == "sampled").order_by(User.id))
        if user.id in wanted
    ]
    if len(users) != len(wanted) or not set(data.problem_ids.tolist()) <= {p["id"] for p in problems}:
        raise ValueError("The files belong to another database. Run ml/build_recommender.py again.")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(data_file, "recommender.npz")
        archive.write(model_file, "solve_model.json")
        archive.writestr("problems.json", json.dumps(problems))
        archive.writestr("users.json", json.dumps(users))
    return len(users)


def read_export(session: Session, source: Path) -> tuple[RecommenderData, bytes]:
    """Read the zip file and replace all ids by those of this database. Safe to repeat."""
    with zipfile.ZipFile(source) as archive:
        problems = json.loads(archive.read("problems.json"))
        users = json.loads(archive.read("users.json"))
        model = archive.read("solve_model.json")
        content = io.BytesIO(archive.read("recommender.npz"))
    data = RecommenderData.load(content)

    problem_ids = import_problems(session, problems)
    user_ids = import_users(session, users)
    data.problem_ids = translate(data.problem_ids, problem_ids)
    data.candidate_ids = translate(data.candidate_ids, problem_ids)
    data.user_ids = translate(data.user_ids, user_ids)

    return data, model


def publish_data(session: Session, source: Path) -> int:
    """Save the files in the database, for Vercel, which has no data folder. The caller commits."""
    data, model = read_export(session, source)
    content = io.BytesIO()
    data.save(content)
    session.execute(delete(RecommenderFiles))
    session.add(RecommenderFiles(id=1, data=content.getvalue(), model=model))
    return len(data.user_ids)


def import_data(session: Session, source: Path, data_file: Path, model_file: Path) -> int:
    """Write the files into the data folder of a server. The caller commits."""
    data, model = read_export(session, source)
    data_file.parent.mkdir(exist_ok=True)
    model_file.write_bytes(model)
    # Last, and in one step: a running backend reads both files again when this one changes.
    unfinished = data_file.with_name("recommender_unfinished.npz")
    data.save(unfinished)
    unfinished.replace(data_file)
    return len(data.user_ids)


def translate(ids: np.ndarray, new_ids: dict[int, int]) -> np.ndarray:
    return np.array([new_ids[id_] for id_ in ids.tolist()], dtype=ids.dtype)


def import_problems(session: Session, problems: list[dict]) -> dict[int, int]:
    """Add problems that the server does not know. Returns {exported id: id on this server}."""
    insert_rows(
        session,
        # The server refreshes its own list every day, so what it already has is not older.
        pg_insert(Problem).on_conflict_do_nothing(index_elements=["contest_id", "index"]),
        [{name: problem[name] for name in PROBLEM_FIELDS} for problem in problems],
    )
    here = {
        (contest_id, index): id_
        for id_, contest_id, index in session.execute(
            select(Problem.id, Problem.contest_id, Problem.index)
        )
    }
    new_ids = {p["id"]: here[(p["contest_id"], p["index"])] for p in problems}
    for problem in problems:  # twins: a few hundred
        if (original := problem["canonical_problem_id"]) is not None:
            session.execute(
                update(Problem)
                .where(Problem.id == new_ids[problem["id"]], Problem.in_problemset.is_(False))
                .values(canonical_problem_id=new_ids[original])
            )
    return new_ids


def import_users(session: Session, users: list[dict]) -> dict[int, int]:
    """Add sampled users without any history. Returns {exported id: id on this server}.

    Somebody who already used this server keeps their row and their history. They are found by
    their handle, so that the recommender does not count them as similar to themselves.
    """
    insert_rows(
        session,
        pg_insert(User).on_conflict_do_nothing(index_elements=[func.lower(User.handle)]),
        [
            {"handle": user["handle"], "band": user["band"], "source": "sampled",
             "fetch_status": "pending"}
            for user in users
        ],  # fmt: skip
    )
    here = {
        handle: id_ for id_, handle in session.execute(select(User.id, func.lower(User.handle)))
    }
    return {user["id"]: here[user["handle"].lower()] for user in users}
