"""Shared test setup.

Database tests use a separate database called <POSTGRES_DB>_test. It is created here if needed
and built with the real migrations. Your collected data is never touched.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session

from app.api import limits
from app.config import Settings
from app.models import Account, HandleClaim, User
from app.services.accounts import start_session

BACKEND = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def test_engine():
    url = Settings().database_url
    test_name = f"{url.database}_test"

    # CREATE DATABASE cannot run inside a transaction, hence AUTOCOMMIT.
    admin = create_engine(url, isolation_level="AUTOCOMMIT", connect_args={"connect_timeout": 3})
    with admin.connect() as connection:
        found = connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": test_name}
        )
        if not found:
            connection.execute(text(f'CREATE DATABASE "{test_name}"'))
    admin.dispose()

    engine = create_engine(url.set(database=test_name))
    with engine.begin() as connection:
        config = Config(BACKEND / "alembic.ini")
        config.attributes["connection"] = connection  # used by alembic/env.py
        command.upgrade(config, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def engine(test_engine):
    """The test database, emptied before each test."""
    with test_engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE accounts, users, problems, submissions, rating_changes, recommender_files "
                "RESTART IDENTITY CASCADE"
            )
        )
        connection.execute(text("UPDATE api_rate_limit SET next_request_at = now()"))
    return test_engine


@pytest.fixture(autouse=True)
def empty_limits():
    """Every test starts as a visitor who has not used anything yet."""
    for limit in (limits.RUNS, limits.LOOKUPS, limits.PROOFS):
        limit.uses.clear()


@pytest.fixture
def load_fixture():
    """Read a saved Codeforces API response."""
    return lambda name: json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def sign_in(engine, api, handle=None):
    """Sign the test browser in to a new account, which owns this stored handle if one is given."""
    with Session(engine) as session, session.begin():
        account = Account()
        session.add(account)
        session.flush()
        if handle is not None:
            user_id = session.scalars(
                select(User.id).where(func.lower(User.handle) == handle.lower())
            ).one()
            claim = HandleClaim(account_id=account.id, user_id=user_id, active=True,
                                verified_at=datetime.now(UTC))  # fmt: skip
            session.add(claim)
        api.cookies.set("cf_coach_session", start_session(session, account.id))
        return account.id
