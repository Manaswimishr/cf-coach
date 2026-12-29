"""Verify with Codeforces, with a fake Codeforces."""

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx2
import jwt
import pytest
from conftest import sign_in
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.access import get_settings
from app.api.auth import get_http
from app.api.codeforces_login import get_rate_limiter
from app.api.profile import get_client
from app.codeforces.client import CodeforcesUnavailable
from app.config import Settings
from app.db import get_engine, get_session
from app.main import app
from app.models import HandleClaim, User

APP_URL = "http://localhost:5173"
SECRET = "the-client-secret-which-is-long-enough-for-hs256"


class FakeCodeforces:
    """The token address, the rate limiter and the API client in one."""

    def __init__(self):
        now = datetime.now(UTC)
        self.claims = {"iss": "https://codeforces.com", "aud": "cf-id", "sub": "1", "iat": now,
                       "exp": now + timedelta(minutes=5), "handle": "Owner", "rating": 1132}  # fmt: skip
        self.key, self.algorithm = SECRET, "HS256"
        self.answer = None  # instead of a token
        self.requests = []
        self.waited = 0

    def respond(self, request):
        self.requests.append(parse_qs(request.content.decode()))
        token = jwt.encode(self.claims, self.key, algorithm=self.algorithm)
        return httpx2.Response(200, json=self.answer or {"id_token": token})

    def wait(self):
        self.waited += 1

    def get_submissions(self, handle):
        raise CodeforcesUnavailable("down")


@pytest.fixture
def codeforces():
    return FakeCodeforces()


@pytest.fixture
def browser(engine, codeforces):
    def session_for_test():
        with Session(engine) as session:
            yield session

    settings = Settings(_env_file=None, postgres_user="u", postgres_password="p", postgres_db="d",
                        app_url=APP_URL, codeforces_client_id="cf-id",
                        codeforces_client_secret=SECRET)  # fmt: skip
    http = httpx2.Client(transport=httpx2.MockTransport(codeforces.respond))
    app.dependency_overrides = {
        get_engine: lambda: engine, get_session: session_for_test, get_client: lambda: codeforces,
        get_settings: lambda: settings, get_http: lambda: http, get_rate_limiter: lambda: codeforces,
    }  # fmt: skip
    with Session(engine) as session, session.begin():
        for handle in ("owner", "other"):
            session.add(User(handle=handle, source="on_demand", fetch_status="done",
                             fetched_at=datetime.now(UTC)))  # fmt: skip
    yield TestClient(app, base_url=APP_URL, follow_redirects=False)
    app.dependency_overrides = {}


def start(browser, handle="owner"):
    """Click the button. Returns what we send to Codeforces."""
    response = browser.get("/auth/codeforces/verify", params={"handle": handle})
    assert response.status_code == 303
    address, _, query = response.headers["location"].partition("?")
    assert address == "https://codeforces.com/oauth/authorize"
    return {key: values[0] for key, values in parse_qs(query).items()}


def come_back(browser, **params):
    response = browser.get("/auth/codeforces/callback", params=params)
    assert response.status_code == 303
    location = response.headers["location"]
    assert location.startswith(f"{APP_URL}/?")  # never anywhere else
    return parse_qs(urlsplit(location).query)["sign_in"][0]


def verify(browser, handle="owner"):
    return come_back(browser, state=start(browser, handle)["state"], code="one-time-code")


def verified_handle(browser):
    return browser.get("/me").json()["account"]["handle"]


def test_verify(browser, engine, codeforces):
    sign_in(engine, browser)
    assert browser.get("/me").json()["verify_with_codeforces"] is True
    sent = start(browser)
    callback = f"{APP_URL}/api/auth/codeforces/callback"
    assert (sent["client_id"], sent["scope"], sent["redirect_uri"]) == ("cf-id", "openid", callback)
    assert verify(browser) == "verified"
    assert verified_handle(browser) == "owner"
    assert browser.get("/users/owner/revisit").status_code == 200
    [request] = codeforces.requests
    assert (request["code"], request["client_secret"]) == (["one-time-code"], [SECRET])
    assert request["redirect_uri"] == [callback]
    assert codeforces.waited == 1  # it obeys the rate limit


def test_it_is_not_a_way_to_sign_in(browser, codeforces):
    assert browser.get("/auth/codeforces/verify?handle=owner").status_code == 401
    assert come_back(browser, state="", code="c") == "verify_expired"
    assert browser.get("/auth/codeforces/login").status_code == 422  # no such provider
    assert codeforces.requests == []


def test_the_newest_proof_wins_here_too(browser, engine):
    first = sign_in(engine, browser, "owner")
    second = sign_in(engine, browser)
    assert first != second
    assert verify(browser) == "verified"
    assert verified_handle(browser) == "owner"


def test_verifying_again_keeps_the_same_claim(browser, engine):
    sign_in(engine, browser, "owner")
    with Session(engine) as session:
        before = session.scalars(select(HandleClaim.id)).all()
    assert verify(browser) == "verified"
    with Session(engine) as session:
        assert session.scalars(select(HandleClaim.id)).all() == before  # so saved clicks stay
    assert verified_handle(browser) == "owner"


def test_another_handle_changes_nothing(browser, engine):
    sign_in(engine, browser, "other")
    assert verify(browser, "somebody_else") == "other_handle"  # Codeforces says "Owner"
    assert verified_handle(browser) == "other"


@pytest.mark.parametrize("change", [
    {"key": "a-different-secret-that-is-also-long-enough"},  # forged
    {"algorithm": "none", "key": None},  # not signed at all
    {"algorithm": "HS512"},
    {"exp": datetime(2020, 1, 1, tzinfo=UTC)},  # expired
    {"aud": "another-app"},
    {"iss": "https://evil.example"},
    {"handle": None},
    {"handle": ["owner"]},
])  # fmt: skip
def test_bad_tokens_prove_nothing(browser, engine, codeforces, change, caplog):
    sign_in(engine, browser)
    for name, value in change.items():
        if name in ("key", "algorithm"):
            setattr(codeforces, name, value)
        else:
            codeforces.claims[name] = value
    assert verify(browser) == "verify_failed"
    assert verified_handle(browser) is None
    assert "eyJ" not in caplog.text and SECRET not in caplog.text  # no token in the log


@pytest.mark.parametrize("missing", ["exp", "iat", "aud", "iss", "handle"])
def test_every_part_of_the_token_is_required(browser, engine, codeforces, missing):
    sign_in(engine, browser)
    del codeforces.claims[missing]
    assert verify(browser) == "verify_failed"


def test_a_slightly_wrong_clock_is_fine(browser, engine, codeforces):
    sign_in(engine, browser)
    codeforces.claims["iat"] = datetime.now(UTC) + timedelta(seconds=30)
    codeforces.claims["exp"] = datetime.now(UTC) - timedelta(seconds=30)
    assert verify(browser) == "verified"


def test_other_problems_lead_back_to_the_page(browser, engine, codeforces):
    sign_in(engine, browser)
    assert come_back(browser, state=start(browser)["state"], error="access_denied") == "verify_cancelled"
    codeforces.answer = {"error": "invalid_request"}  # Codeforces says this with status 200
    assert verify(browser) == "verify_failed"
    codeforces.answer = {"id_token": "nonsense"}
    assert verify(browser) == "verify_failed"
    # Codeforces confirms a handle that we have not stored, but its API is down.
    codeforces.answer, codeforces.claims["handle"] = None, "new_user"
    assert verify(browser, "new_user") == "verify_failed"
    assert verified_handle(browser) is None


def test_only_the_same_browser_and_account_can_finish(browser, engine, codeforces):
    sign_in(engine, browser)
    start(browser)
    assert come_back(browser, state="wrong", code="c") == "verify_expired"
    state = start(browser)["state"]
    sign_in(engine, browser)  # another account in the same browser
    assert come_back(browser, state=state, code="c") == "verify_expired"
    assert codeforces.requests == []


def test_a_verification_works_only_once(browser, engine):
    sign_in(engine, browser)
    state = start(browser)["state"]
    assert come_back(browser, state=state, code="c") == "verified"
    assert come_back(browser, state=state, code="c") == "verify_expired"


def test_strange_handles_are_refused_at_the_start(browser, engine):
    sign_in(engine, browser)
    response = browser.get("/auth/codeforces/verify", params={"handle": "a|b\r\nc"})
    assert response.status_code == 404


def test_without_keys_only_the_compilation_error_is_left(browser, engine):
    sign_in(engine, browser)
    empty = Settings(_env_file=None, postgres_user="u", postgres_password="p", postgres_db="d")
    app.dependency_overrides[get_settings] = lambda: empty
    assert browser.get("/me").json()["verify_with_codeforces"] is False
    assert browser.get("/auth/codeforces/verify?handle=owner").status_code == 503
