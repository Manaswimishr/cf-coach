"""Database engine and per-request sessions."""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.config import Settings


@lru_cache
def get_engine() -> Engine:
    """Create the engine (and its connection pool) once, on first use."""
    return create_engine(
        Settings().database_url,
        # Test a pooled connection before using it, so a database restart is harmless.
        pool_pre_ping=True,
        # Keep error messages short: do not print thousands of rows.
        hide_parameters=True,
        # Fail after 3 seconds instead of hanging when the database is down.
        connect_args={"connect_timeout": 3},
    )


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed afterwards."""
    with Session(get_engine()) as session:
        yield session
