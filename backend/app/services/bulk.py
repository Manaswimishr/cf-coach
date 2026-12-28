"""Inserts many rows with few statements."""

from sqlalchemy import Insert
from sqlalchemy.orm import Session

# PostgreSQL allows 65,535 values in one statement. Our widest table has 11 columns.
ROWS_PER_STATEMENT = 1000


def insert_rows(session: Session, statement: Insert, rows: list[dict]) -> None:
    """Run one INSERT with many rows at a time: INSERT ... VALUES (...), (...), (...).

    Do not use session.execute(statement, rows) instead. It sends one INSERT for each row and
    receives thousands of answers while still sending. On Windows, that broke the connection to
    PostgreSQL in Docker Desktop.
    """
    for start in range(0, len(rows), ROWS_PER_STATEMENT):
        session.execute(statement.values(rows[start : start + ROWS_PER_STATEMENT]))
