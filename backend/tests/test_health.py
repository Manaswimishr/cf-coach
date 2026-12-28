from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db import get_session
from app.main import app


def get_health(database_url: str):
    """Call /health with the app connected to the given database."""
    engine = create_engine(database_url)

    def session_for_test():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = session_for_test
    try:
        return TestClient(app).get("/health")
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_health_ok_when_database_answers():
    # In-memory SQLite is enough here: the check only runs SELECT 1.
    response = get_health("sqlite://")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_health_503_without_details_when_database_is_down():
    # Nothing listens on port 1, so the connection is refused.
    response = get_health("postgresql+psycopg://user:secret@127.0.0.1:1/none")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "unavailable"}
