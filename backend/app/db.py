"""Database engine and per-request sessions."""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import URL, Engine, create_engine
from sqlalchemy.orm import Session

from app.config import Settings


@lru_cache
def get_engine() -> Engine:
    """Create the engine (and its connection pool) once, on first use."""
    return make_engine(Settings().database_url)


def make_engine(url: URL) -> Engine:
    on_this_computer = url.host in ("127.0.0.1", "localhost", "db")
    return create_engine(
        url,
        # Test a pooled connection before using it, so a database restart is harmless.
        pool_pre_ping=True,
        # Keep error messages short: do not print thousands of rows.
        hide_parameters=True,
        connect_args={
            # Fail after a few seconds instead of hanging when the database is down. An online
            # database sleeps when nobody uses it, and needs a moment to wake up.
            "connect_timeout": 3 if on_this_computer else 15,
            # Online databases share connections between visitors. A statement that was prepared on
            # one connection would then be missing on the next one.
            "prepare_threshold": 5 if on_this_computer else None,
        },
    )


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed afterwards."""
    with Session(get_engine()) as session:
        yield session
