"""Link copies of the same problem in the stored data. Uses no network.

    python scripts/link_twins.py

Safe to run at any time and as often as you like, also while the collector is running. The
collector does the same at the end of each run.
"""

import csv
import logging
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))  # lets this script import the backend's code

from sqlalchemy import Engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db import get_engine  # noqa: E402
from app.services.problems import TwinPair, link_twins  # noqa: E402

logger = logging.getLogger("link_twins")
DATA = REPO_ROOT / "data"


def update_twins(engine: Engine, folder: Path = DATA) -> None:
    """Link all twins and write the pairs to two files, to be checked by hand."""
    with Session(engine) as session, session.begin():
        pairs = link_twins(session)
        adjacent = [to_row(pair) for pair in pairs if pair.rule == "adjacent"]
        wide = [to_row(pair) for pair in pairs if pair.rule == "wide"]
    folder.mkdir(exist_ok=True)
    write_pairs(folder / "twin_pairs.csv", adjacent)
    write_pairs(folder / "twin_pairs_wide.csv", wide)


def to_row(pair: TwinPair) -> list:
    twin, original = pair.twin, pair.original
    return [
        twin.name,
        f"{twin.contest_id}{twin.index}",
        twin.rating,
        f"{original.contest_id}{original.index}",
        original.rating,
        abs(twin.contest_id - original.contest_id),
        f"https://codeforces.com/contest/{twin.contest_id}/problem/{twin.index}",
        f"https://codeforces.com/contest/{original.contest_id}/problem/{original.index}",
    ]


def write_pairs(path: Path, rows: list[list]) -> None:
    # utf-8-sig makes Excel show non-English names correctly.
    with open(path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(
            ["name", "twin", "twin_rating", "original", "original_rating", "contest_gap",
             "twin_url", "original_url"]
        )  # fmt: skip
        writer.writerows(rows)
    logger.info("%d twin pairs in %s", len(rows), path)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    update_twins(get_engine())
