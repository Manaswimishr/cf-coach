from sqlalchemy import event, func, insert, select
from sqlalchemy.orm import Session

from app.models import Problem
from app.services.bulk import insert_rows


def problem_rows(count):
    return [
        {
            "contest_id": number,
            "index": "A",
            "name": f"Problem {number}",
            # The first row has no rating, and later rows do: both must be saved correctly.
            "rating": 800 if number % 2 else None,
            "tags": ["dp"] if number % 3 else [],
            "in_problemset": True,
        }
        for number in range(count)
    ]


def test_inserts_all_rows_with_few_statements(engine):
    statements = []
    with Session(engine) as session:
        event.listen(
            session.connection(),
            "before_cursor_execute",
            lambda conn, cursor, sql, params, context, many: statements.append(many),
        )
        insert_rows(session, insert(Problem), problem_rows(2500))
        assert statements == [False, False, False]  # 1000 + 1000 + 500, none row by row
        assert session.scalar(select(func.count()).select_from(Problem)) == 2500
        assert session.scalar(select(func.count(Problem.rating))) == 1250
        assert session.scalar(select(Problem.tags).where(Problem.contest_id == 2499)) == []


def test_no_rows_is_fine(engine):
    with Session(engine) as session:
        insert_rows(session, insert(Problem), [])
