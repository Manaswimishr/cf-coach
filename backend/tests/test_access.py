"""Only the verified owner may see private data. The backend must refuse everybody else."""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import sign_in
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.access import get_settings
from app.api.profile import get_client
from app.config import Settings
from app.db import get_engine, get_session
from app.main import app
from app.models import HandleClaim, LoginSession, User
from app.services import recommendations

APP_URL = "http://localhost:5173"

# Everything that works without signing in. An endpoint that is missing here must refuse strangers,
# so a new one is either private or added to this list on purpose.
PUBLIC = {
    ("get", "/health"),
    ("get", "/users/{handle}/summary"),
    ("get", "/users/{handle}/rating-history"),
    ("get", "/users/{handle}/breakdown"),
    ("get", "/me"),  # says only "not signed in"
    ("get", "/auth/{provider}/login"),
    ("get", "/auth/{provider}/callback"),
    ("post", "/visualizer"),  # strangers may run code: see test_visualizer_api.py
    ("get", "/auth/codeforces/callback"),  # refuses if nobody is signed in
    ("post", "/auth/logout"),
}
# These work for every signed-in account, and only on that account itself.
ANY_ACCOUNT = {
    ("delete", "/me"),
    ("post", "/me/proof"),
    ("post", "/me/proof/check"),
    ("get", "/auth/{provider}/link"),
    ("get", "/auth/codeforces/verify"),
}
ALL = {(method, path) for path, methods in app.openapi()["paths"].items() for method in methods}
OWNER_ONLY = sorted(ALL - PUBLIC - ANY_ACCOUNT)


class NoCodeforces:
    """Fails the test if a refused request still reaches Codeforces."""

    def __getattr__(self, name):
        raise AssertionError(f"{name} was called")


@pytest.fixture
def api(engine):
    def session_for_test():
        with Session(engine) as session:
            yield session

    settings = Settings(_env_file=None, postgres_user="u", postgres_password="p", postgres_db="d",
                        app_url=APP_URL)  # fmt: skip
    app.dependency_overrides = {
        get_engine: lambda: engine,
        get_session: session_for_test,
        get_client: NoCodeforces,
        get_settings: lambda: settings,
    }
    with Session(engine) as session, session.begin():
        for handle in ("owner", "somebody"):
            session.add(User(handle=handle, source="on_demand", fetch_status="done",
                             fetched_at=datetime.now(UTC)))  # fmt: skip
    yield TestClient(app, follow_redirects=False)
    app.dependency_overrides = {}


def ask(api, method, path, handle="owner"):
    address = path.format(handle=handle, key="1-A", provider="github")
    return api.request(method, address, json={} if method in ("post", "put") else None)


def test_the_lists_are_complete():
    assert PUBLIC | ANY_ACCOUNT <= ALL  # no typing mistakes
    private = {path.removeprefix("/users/{handle}/") for _, path in OWNER_ONLY}
    assert {"topics", "activity", "details", "recommendations", "revisit"} <= private


@pytest.mark.parametrize(("method", "path"), OWNER_ONLY)
def test_private_data_is_only_for_the_owner(api, engine, method, path, monkeypatch, tmp_path):
    monkeypatch.setattr(recommendations, "DATA_FILE", tmp_path / "nothing.npz")

    def refused(status, code, handle="owner"):
        response = ask(api, method, path, handle)
        assert (response.status_code, response.json()["code"]) == (status, code)

    refused(401, "not_signed_in")
    api.cookies.set("cf_coach_session", "invented")
    refused(401, "not_signed_in")
    sign_in(engine, api)  # signed in, nothing verified
    refused(403, "not_the_owner")
    sign_in(engine, api, "somebody")  # the owner of another handle
    refused(403, "not_the_owner")
    refused(403, "not_the_owner", handle="does_not_exist")  # reveals nothing

    # The owner gets past the check, whatever the endpoint then says about the empty database.
    sign_in(engine, api, "owner")
    assert ask(api, method, path, "OWNER").status_code not in (401, 403)
    with Session(engine) as session, session.begin():
        session.execute(update(HandleClaim).values(active=False))  # a newer proof won
    refused(403, "not_the_owner")


@pytest.mark.parametrize(("method", "path"), sorted(ANY_ACCOUNT))
def test_account_actions_need_a_sign_in(api, method, path):
    assert ask(api, method, path).status_code == 401


def test_public_answers_contain_nothing_private(api, engine):
    schemas = app.openapi()["components"]["schemas"]
    assert set(schemas["SummaryResponse"]["properties"]) == {
        "handle", "rating", "max_rating", "contests", "solved", "fetched_at",
    }  # fmt: skip
    assert set(schemas["BreakdownResponse"]["properties"]) == {"solved_by_rating", "solved_unrated"}
    assert api.get("/me").json()["account"] is None


def test_the_api_documentation_is_hidden(api):
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert api.get(path).status_code == 404


def test_an_expired_session_is_refused(api, engine):
    sign_in(engine, api, "owner")
    assert api.get("/users/owner/revisit").status_code == 200
    with Session(engine) as session, session.begin():
        past = datetime.now(UTC) - timedelta(seconds=1)
        session.execute(update(LoginSession).values(expires_at=past))
    assert api.get("/users/owner/revisit").status_code == 401


def test_private_answers_are_not_cached(api, engine):
    sign_in(engine, api, "owner")
    assert api.get("/users/owner/revisit").headers["cache-control"] == "no-store"


def test_other_websites_cannot_change_anything(api, engine):
    sign_in(engine, api, "owner")
    for origin in ("https://evil.example", "null", "http://localhost:9999"):
        response = api.delete("/me", headers={"Origin": origin})
        assert (response.status_code, response.json()["code"]) == (403, "wrong_origin")
    assert api.delete("/me", headers={"Origin": APP_URL}).status_code == 204
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(HandleClaim)) == 0
        assert session.scalar(select(func.count()).select_from(User)) == 2  # public data stays
