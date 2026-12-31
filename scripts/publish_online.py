"""Prepare the online database, and publish the recommendations to it.

    python scripts/publish_online.py

Run it on the computer with the collected data, before the first visit of the site, after every
ml/build_recommender.py, and after an update that changes the tables. It needs the line
ONLINE_DATABASE_URL=... in .env. Safe to repeat: accounts and looked-up users stay.
"""

import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))  # lets this script import the backend's code

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import Engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import Settings, for_psycopg  # noqa: E402
from app.db import get_engine, make_engine  # noqa: E402
from app.services.recommendations import DATA_FILE, MODEL_FILE  # noqa: E402
from app.services.transfer import export_data, publish_data  # noqa: E402


def update_tables(engine: Engine) -> None:
    config = Config(REPO_ROOT / "backend" / "alembic.ini")
    with engine.begin() as connection:
        config.attributes["connection"] = connection  # used by alembic/env.py
        command.upgrade(config, "head")


def publish(here: Engine, online: Engine) -> int:
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "recommendations.zip"
        with Session(here) as session:
            export_data(session, DATA_FILE, MODEL_FILE, file)
        with Session(online) as session, session.begin():
            return publish_data(session, file)


def main() -> None:
    address = Settings().online_database_url.get_secret_value()
    if not address:
        raise SystemExit("Add the line ONLINE_DATABASE_URL=... to .env. See docs/deployment.md.")
    online = make_engine(for_psycopg(address))
    here = get_engine().url
    there = online.url
    if (there.host, there.port, there.database) == (here.host, here.port, here.database):
        raise SystemExit("ONLINE_DATABASE_URL is the database of this computer.")
    print("Updating the tables online...")
    update_tables(online)
    if not DATA_FILE.exists():
        print("The tables are ready. There are no recommendations to publish yet: first run")
        print("python ml/build_recommender.py, and then this script again.")
        return
    print("Publishing the recommendations. This can take a few minutes...")
    count = publish(get_engine(), online)
    print(f"Done: the recommendations of {count} sampled users are online.")


if __name__ == "__main__":
    main()
