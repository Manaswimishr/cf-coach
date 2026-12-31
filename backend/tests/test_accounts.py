"""Signing in with a fake Google and GitHub, linking, and proving a handle."""

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest
from conftest import sign_in
from fastapi.testclient import TestClient
from pydantic import TypeAdapter
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.access import get_settings
from app.api.auth import get_http
from app.api.profile import get_client
from app.codeforces.client import HandleNotFound
from app.codeforces.schemas import ApiRatingChange, ApiSubmission
from app.config import Settings
from app.db import get_engine, get_session
from app.main import app
from app.models import (
    Account,
    HandleClaim,
    HandleProof,
    Identity,
    LoginSession,
    Problem,
    RevisitSkip,
    SavedRecommendation,
    Submission,
    User,
)
from app.models.base import Base
from app.services.accounts import hash_token
from app.services.user_history import save_user_history

APP_URL = "http://localhost:5173"


class FakeProviders:
    """Answers like Google and GitHub. `person` is whoever is signed in there."""

    def __init__(self):
        self.person = {"sub": "g1", "id": 1, "name": "Asha", "login": "asha",
                       "email": "same@example.com"}  # fmt: skip
        self.token = {"access_token": "secret-token"}
        self.status = 200
        self.requests = []

    def answer(self, request):
        self.requests.append(request)
        if request.method == "POST":
            return httpx2.Response(self.status, json=self.token)
        assert request.headers["authorization"] == "Bearer secret-token"
        return httpx2.Response(200, json=self.person)


class FakeCodeforces:
    """`submissions` are what the API would return, the newest first."""

    def __init__(self):
        self.submissions = []
        self.rating_changes = []

    def get_submissions(self, handle):
        if handle == "nobody":
            raise HandleNotFound("handle: User with handle nobody not found")
        return self.submissions

    def get_recent_submissions(self, handle, count):
        return self.submissions[:count]

    def get_rating_changes(self, handle):
        return self.rating_changes

    def submit(self, id_, contest_id, index="A", verdict="COMPILATION_ERROR", team=False):
        members = [{"handle": "owner"}, {"handle": "friend"}][: 2 if team else 1]
        self.submissions.insert(0, ApiSubmission.model_validate({
            "id": id_, "creationTimeSeconds": 1_790_000_000 + id_,
            "problem": {"contestId": contest_id, "index": index, "name": "p", "tags": []},
            "author": {"members": members, "participantType": "PRACTICE"},
            "programmingLanguage": "C++17", "verdict": verdict, "passedTestCount": 0,
            "timeConsumedMillis": 0, "memoryConsumedBytes": 0,
        }))  # fmt: skip


@pytest.fixture
def providers():
    return FakeProviders()


@pytest.fixture
def codeforces():
    return FakeCodeforces()


@pytest.fixture
def new_browser(engine, providers, codeforces):
    def session_for_test():
        with Session(engine) as session:
            yield session

    settings = Settings(_env_file=None, postgres_user="u", postgres_password="p", postgres_db="d",
                        app_url=APP_URL, google_client_id="google-id", google_client_secret="gs",
                        github_client_id="github-id", github_client_secret="hs")  # fmt: skip
    http = httpx2.Client(transport=httpx2.MockTransport(providers.answer))
    app.dependency_overrides = {
        get_engine: lambda: engine, get_session: session_for_test, get_client: lambda: codeforces,
        get_settings: lambda: settings, get_http: lambda: http,
    }  # fmt: skip
    with Session(engine) as session, session.begin():
        # Only problem 10 may be chosen for a proof.
        for contest_id, rating, tags, listed in [
            (10, 800, [], True), (11, None, [], True), (12, 800, ["*special"], True),
            (13, 800, [], False),
        ]:  # fmt: skip
            session.add(Problem(contest_id=contest_id, index="A", name="p", rating=rating, tags=tags,
                                in_problemset=listed, updated_at=datetime.now(UTC)))  # fmt: skip
        for handle in ("owner", "other"):
            session.add(User(handle=handle, source="on_demand", fetch_status="done",
                             fetched_at=datetime.now(UTC)))  # fmt: skip
    yield lambda: TestClient(app, base_url=APP_URL, follow_redirects=False)
    app.dependency_overrides = {}


@pytest.fixture
def browser(new_browser):
    return new_browser()


def go_through(browser, provider="github", action="login", **changes):
    """What the browser does: our link, the provider, and back. Returns our final answer."""
    start = browser.get(f"/auth/{provider}/{action}")
    assert start.status_code == 303
    query = {key: values[0] for key, values in parse_qs(urlsplit(start.headers["location"]).query).items()}
    params = {"code": "one-time-code", "state": query["state"], **changes}
    return browser.get(f"/auth/{provider}/callback", params=params)


def result(response):
    assert response.status_code == 303
    address, _, value = response.headers["location"].partition("/?sign_in=")
    assert address == APP_URL  # never anywhere else
    return value


def account_of(browser):
    return browser.get("/me").json()["account"]


def count(engine, model):
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(model))


# Signing in


@pytest.mark.parametrize(("provider", "name"), [("google", "Asha"), ("github", "asha")])
def test_sign_in_and_out(browser, engine, provider, name):
    assert browser.get("/me").json() == {
        "account": None, "providers": ["google", "github"], "verify_with_codeforces": False, "visualizer": True,
    }  # fmt: skip
    assert result(go_through(browser, provider)) == "ok"
    assert account_of(browser) == {
        "identities": [{"provider": provider, "name": name}], "handle": None, "proof": None,
    }  # fmt: skip
    token = browser.cookies["cf_coach_session"]
    with Session(engine) as session:
        assert session.scalar(select(LoginSession.token_hash)) == hash_token(token) != token

    assert browser.post("/auth/logout").status_code == 204
    browser.cookies.set("cf_coach_session", token)  # an old copy of the cookie is worthless
    assert account_of(browser) is None


def test_the_same_person_gets_the_same_account(new_browser, engine, providers):
    go_through(new_browser())
    providers.person["login"] = "asha-renamed"
    second = new_browser()
    go_through(second)
    assert count(engine, Account) == 1
    assert account_of(second)["identities"][0]["name"] == "asha-renamed"


def test_requests_to_the_provider(browser, providers):
    start = browser.get("/auth/google/login")
    query = parse_qs(urlsplit(start.headers["location"]).query)
    assert query["redirect_uri"] == [f"{APP_URL}/api/auth/google/callback"]
    assert query["scope"] == ["openid profile"]  # no email
    assert query["code_challenge_method"] == ["S256"]
    assert "client_secret" not in start.headers["location"]
    go_through(browser, "google")
    sent = parse_qs(providers.requests[0].content.decode())
    assert (sent["code"], sent["client_secret"]) == (["one-time-code"], ["gs"])
    assert sent["code_verifier"][0] not in start.headers["location"]


def test_cookies_are_protected(browser):
    header = go_through(browser).headers.get_list("set-cookie")
    [cookie] = [value for value in header if value.startswith("cf_coach_session=")]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie


def test_callbacks_that_this_browser_did_not_start_are_refused(browser, new_browser, engine, providers):
    assert result(go_through(browser, state="wrong")) == "expired"
    assert result(new_browser().get("/auth/github/callback?code=c&state=")) == "expired"
    # A sign-in started with GitHub cannot be finished with Google.
    browser.get("/auth/github/login")
    state = browser.cookies["cf_coach_flow"].strip('"').split(".")[2]
    assert result(browser.get(f"/auth/google/callback?code=c&state={state}")) == "expired"
    assert providers.requests == [] and count(engine, Account) == 0


def test_problems_at_the_provider(browser, engine, providers, caplog):
    assert result(go_through(browser, error="access_denied", code="")) == "cancelled"
    providers.token = {"error": "bad_verification_code"}  # GitHub says this with status 200
    assert result(go_through(browser)) == "failed"
    providers.token, providers.person = {"access_token": "secret-token"}, {"message": "?"}
    assert result(go_through(browser)) == "failed"
    providers.status = 500
    assert result(go_through(browser)) == "failed"
    assert count(engine, Account) == 0
    assert "secret-token" not in caplog.text and "one-time-code" not in caplog.text


def test_a_provider_that_is_not_set_up(browser):
    empty = Settings(_env_file=None, postgres_user="u", postgres_password="p", postgres_db="d")
    app.dependency_overrides[get_settings] = lambda: empty
    assert browser.get("/auth/github/login").status_code == 503
    assert browser.get("/me").json()["providers"] == []


# Linking


def test_adding_the_other_provider_to_the_same_account(browser, new_browser, engine):
    go_through(browser, "google")
    assert result(go_through(browser, "github", "link")) == "linked"
    assert [i["provider"] for i in account_of(browser)["identities"]] == ["github", "google"]
    second = new_browser()
    go_through(second, "github")
    assert len(account_of(second)["identities"]) == 2
    assert count(engine, Account) == 1
    assert result(go_through(browser, "github", "link")) == "linked"  # again: no change


def test_accounts_are_never_merged_by_email(new_browser, engine):
    go_through(new_browser(), "google")
    go_through(new_browser(), "github")  # the same email address at both
    assert count(engine, Account) == 2
    assert not any("email" in column.name for column in Identity.__table__.columns)


def test_a_login_with_its_own_account_cannot_be_added(browser, new_browser, engine):
    go_through(new_browser(), "github")
    go_through(browser, "google")
    assert result(go_through(browser, "github", "link")) == "belongs_to_other_account"
    assert len(account_of(browser)["identities"]) == 1
    assert count(engine, Account) == 2


def test_only_one_login_per_provider(browser, providers):
    go_through(browser, "github")
    providers.person["id"] = 2
    assert result(go_through(browser, "github", "link")) == "provider_already_linked"


def test_linking_needs_a_sign_in_until_the_end(browser):
    assert browser.get("/auth/github/link").status_code == 401
    go_through(browser, "google")
    start = browser.get("/auth/github/link")
    state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
    browser.post("/auth/logout")
    answer = browser.get("/auth/github/callback", params={"code": "c", "state": state})
    assert result(answer) == "expired"
    assert account_of(browser) is None


# Proving a handle


def begin(browser, handle="owner"):
    response = browser.post("/me/proof", json={"handle": handle})
    assert response.status_code == 200
    return response.json()


def check(browser):
    response = browser.post("/me/proof/check")
    return "ok" if response.status_code == 204 else response.json()["code"]


def verify(browser, codeforces, submission_id):
    begin(browser)
    codeforces.submit(submission_id, 10)
    assert check(browser) == "ok"


def test_proving_a_handle(browser, codeforces):
    go_through(browser)
    codeforces.submit(100, 10)  # an old compilation error on the same problem
    proof = begin(browser, "OWNER")
    assert (proof["handle"], proof["problem"]["key"]) == ("owner", "10-A")
    assert account_of(browser)["proof"] == proof
    assert check(browser) == "proof_not_found"
    codeforces.submit(101, 10)
    assert check(browser) == "ok"
    assert (account_of(browser)["handle"], account_of(browser)["proof"]) == ("owner", None)
    assert browser.get("/users/owner/revisit").status_code == 200
    assert browser.get("/users/other/revisit").status_code == 403


@pytest.mark.parametrize("wrong", [
    {"contest_id": 11}, {"contest_id": 10, "index": "B"}, {"contest_id": 10, "verdict": "OK"},
    {"contest_id": 10, "verdict": None}, {"contest_id": 10, "team": True},
])  # fmt: skip
def test_other_submissions_prove_nothing(browser, codeforces, wrong):
    go_through(browser)
    begin(browser)
    codeforces.submit(101, **wrong)
    assert check(browser) == "proof_not_found"
    assert account_of(browser)["handle"] is None


def test_a_proof_ends_after_ten_minutes(browser, codeforces, engine):
    go_through(browser)
    assert check(browser) == "proof_expired"  # never started
    begin(browser)
    codeforces.submit(101, 10)
    with Session(engine) as session:
        left = session.scalar(select(HandleProof.expires_at)) - datetime.now(UTC)
        assert timedelta(minutes=9) < left <= timedelta(minutes=10)
        session.execute(update(HandleProof).values(expires_at=datetime.now(UTC)))
        session.commit()
    assert check(browser) == "proof_expired"


def test_unknown_handles(browser):
    go_through(browser)
    for handle in ("nobody", "a;b", ""):
        response = browser.post("/me/proof", json={"handle": handle})
        assert response.json()["code"] == "handle_not_found"


def test_the_newest_proof_wins_and_history_is_not_passed_on(new_browser, codeforces, engine, providers):
    first, second = new_browser(), new_browser()
    go_through(first)
    verify(first, codeforces, 101)
    assert first.put("/users/owner/revisit/10-A/skip").status_code == 204

    providers.person["id"] = 2
    go_through(second)
    verify(second, codeforces, 102)
    assert account_of(first)["handle"] is None
    assert first.get("/users/owner/revisit").status_code == 403
    with Session(engine) as session:
        owner_of_skip = session.scalar(
            select(HandleClaim.account_id).join(RevisitSkip, RevisitSkip.claim_id == HandleClaim.id)
        )
        assert owner_of_skip == 1  # still belongs to the first account

    verify(first, codeforces, 103)  # and it is back after a new proof
    assert account_of(second)["handle"] is None
    assert count(engine, HandleClaim) == 2 and count(engine, RevisitSkip) == 1


def test_an_account_has_one_handle(browser, codeforces):
    go_through(browser)
    verify(browser, codeforces, 101)
    begin(browser, "other")
    codeforces.submit(102, 10)
    assert check(browser) == "ok"
    assert account_of(browser)["handle"] == "other"
    assert browser.get("/users/owner/revisit").status_code == 403


def test_someone_whose_first_submission_is_the_proof_is_fetched_again(browser, codeforces, engine):
    go_through(browser)
    verify(browser, codeforces, 101)
    body = browser.get("/users/owner/details").json()
    assert body["verdicts"] == [{"verdict": "COMPILATION_ERROR", "submissions": 1}]


def test_deleting_an_account_deletes_everything_private(browser, codeforces, engine):
    go_through(browser)
    verify(browser, codeforces, 101)
    browser.put("/users/owner/revisit/10-A/skip")
    browser.post("/users/owner/revisit/10-A/done")
    begin(browser)
    with Session(engine) as session, session.begin():
        claim_id = session.scalar(select(HandleClaim.id))
        problem_id = session.scalar(select(Problem.id).limit(1))
        session.add(SavedRecommendation(claim_id=claim_id, shown_on=datetime.now(UTC).date(),
                                        tab="for_you", position=1, problem_id=problem_id,
                                        reason=""))  # fmt: skip

    # Every table that is not a copy of public Codeforces data. A new table is checked too.
    public = {"users", "problems", "submissions", "rating_changes", "api_rate_limit",
              "recommender_files"}  # fmt: skip
    private = [table for table in Base.metadata.sorted_tables if table.name not in public]

    def rows():
        with Session(engine) as session:
            return {t.name: session.scalar(select(func.count()).select_from(t)) for t in private}

    assert len(private) >= 8 and all(rows().values()), rows()
    assert browser.delete("/me").status_code == 204
    assert not any(rows().values()), rows()
    assert account_of(browser) is None


def test_a_changed_handle_keeps_its_owner(engine, browser, load_fixture):
    """The collector finds a sampled user who was looked up under a new name. The rows are joined."""
    submissions = TypeAdapter(list[ApiSubmission]).validate_python(
        load_fixture("user_status.json")["result"]
    )
    changes = TypeAdapter(list[ApiRatingChange]).validate_python(
        load_fixture("user_rating.json")["result"]
    )
    with Session(engine) as session, session.begin():
        looked_up = session.scalar(select(User).where(User.handle == "other"))
        save_user_history(session, looked_up, submissions, changes)
        session.add(User(handle="old_name", source="sampled"))
    older = sign_in(engine, browser, "old_name")
    newest = sign_in(engine, browser, "other")
    with Session(engine) as session, session.begin():
        kept = session.scalar(select(User).where(User.handle == "old_name"))
        save_user_history(session, kept, submissions, changes)
        kept_id = kept.id
    with Session(engine) as session:
        rows = session.execute(
            select(HandleClaim.account_id, HandleClaim.user_id, HandleClaim.active).order_by("account_id")
        ).all()
        assert rows == [(older, kept_id, False), (newest, kept_id, True)]
        assert session.scalar(select(func.count()).select_from(Submission)) == 7
