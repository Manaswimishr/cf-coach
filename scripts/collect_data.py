"""Collect training data from the Codeforces API into PostgreSQL.

    python scripts/collect_data.py --limit 5      small test: the first 5 users of the sample
    python scripts/collect_data.py                the full run, about 4.5 hours or more
    python scripts/collect_data.py --retry-failed also try users that failed before

Stop it with Ctrl+C at any time. Run the same command again to continue.
"""

import argparse
import csv
import logging
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))  # lets this script import the backend's code

from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.codeforces.client import CodeforcesClient, CodeforcesError  # noqa: E402
from app.codeforces.rate_limiter import RateLimiter  # noqa: E402
from app.db import get_engine  # noqa: E402
from app.models import User  # noqa: E402
from app.services.collector import collect, prepare, users_to_collect  # noqa: E402
from app.services.problems import link_twins  # noqa: E402

logger = logging.getLogger("collect_data")
TWINS_FILE = REPO_ROOT / "data" / "twin_pairs.csv"


def positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def update_twins(engine) -> None:
    """Link Div1/Div2 twins and write every pair to a file, to be checked by hand."""
    with Session(engine) as session, session.begin():
        rows = [
            [
                twin.name,
                f"{twin.contest_id}{twin.index}",
                twin.rating,
                f"{original.contest_id}{original.index}",
                original.rating,
                f"https://codeforces.com/contest/{twin.contest_id}/problem/{twin.index}",
                f"https://codeforces.com/contest/{original.contest_id}/problem/{original.index}",
            ]
            for twin, original in link_twins(session)
        ]
    TWINS_FILE.parent.mkdir(exist_ok=True)
    # utf-8-sig makes Excel show non-English names correctly.
    with open(TWINS_FILE, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(
            ["name", "twin", "twin_rating", "original", "original_rating", "twin_url", "original_url"]
        )
        writer.writerows(rows)
    logger.info("Linked %d twin problems. Check them in %s", len(rows), TWINS_FILE)


def print_status(engine) -> None:
    with Session(engine) as session:
        rows = session.execute(
            select(User.fetch_status, func.count())
            .where(User.source == "sampled")
            .group_by(User.fetch_status)
            .order_by(User.fetch_status)
        ).all()
    logger.info("Whole sample: %s", ", ".join(f"{count} {status}" for status, count in rows))


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect Codeforces data. Safe to stop and rerun.")
    parser.add_argument("--limit", type=positive_int, help="only the first N users of the sample")
    parser.add_argument("--retry-failed", action="store_true", help="also try failed users again")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("httpx2").setLevel(logging.WARNING)  # do not log every request

    engine = get_engine()
    client = CodeforcesClient(RateLimiter(engine))
    try:
        prepare(engine, client)
        user_ids = users_to_collect(engine, args.limit, args.retry_failed)
        logger.info("%d users to collect.", len(user_ids))
        result = collect(engine, client, user_ids)
        update_twins(engine)
    except KeyboardInterrupt:
        logger.info("Stopped. Finished users are saved. Run the same command to continue.")
        return 130
    except CodeforcesError as error:
        logger.error("Could not get the problem list or user list: %s", error)
        return 1

    logger.info(
        "This run: %d done, %d failed, %d not found.", result.done, result.failed, result.not_found
    )
    print_status(engine)
    if result.stopped_early:
        logger.error("Stopped after several failures in a row. Is Codeforces or your internet down?")
    if result.failed:
        logger.info("Run again with --retry-failed to try the failed users again.")
    return 1 if result.stopped_early else 0


if __name__ == "__main__":
    sys.exit(main())
