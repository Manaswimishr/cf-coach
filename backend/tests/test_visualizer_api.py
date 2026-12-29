"""The visualizer endpoint, with a fake code runner. The real one is tested in test_runner.py, and
the real container in visualizer/tests."""

import json
import logging
from datetime import UTC, datetime

import httpx2
import pytest
from conftest import sign_in
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api import limits
from app.api.access import get_settings
from app.api.visualizer import get_runner
from app.config import Settings
from app.db import get_engine, get_session
from app.main import app
from app.models import User
from app.services import visualizer

ADDRESS = "/visualizer"
STEP = {
    "line": 3, "call": 0, "output_length": 0,
    "nodes": [{"number": 1, "type": "Node", "fields": [{"name": "next", "value": "#2"}]}],
    "variables": [
        {"name": "n", "type": "int", "scope": "local", "value": "5"},
        {"name": "a", "type": "int [200]", "scope": "global",
         "value": {"length": 200, "items": ["1", {"length": 1, "items": ["2"]}]}},
    ],
}  # fmt: skip
MAIN = {"function": "main", "arguments": [], "caller": None, "result": None}
FIB = {"function": "fib", "arguments": ["4"], "caller": 0, "result": "3"}
GOOD = {"status": "finished", "message": "The program finished.", "calls": [MAIN, FIB],
        "steps": [STEP], "output": "hi"}  # fmt: skip


class FakeRunner:
    def __init__(self):
        self.answer, self.status, self.received = json.dumps(GOOD).encode(), 200, []
        self.while_running = lambda: None

    def __call__(self, request):
        self.received.append(json.loads(request.content))
        self.while_running()
        return httpx2.Response(self.status, content=self.answer)


@pytest.fixture
def runner():
    return FakeRunner()


@pytest.fixture
def settings():
    return Settings(_env_file=None, postgres_user="u", postgres_password="p", postgres_db="d")


@pytest.fixture
def visitor(engine, runner, settings):
    """A browser that is not signed in."""

    def session_for_test():
        with Session(engine) as session:
            yield session

    app.dependency_overrides = {
        get_engine: lambda: engine,
        get_session: session_for_test,
        get_settings: lambda: settings,
        get_runner: lambda: httpx2.Client(transport=httpx2.MockTransport(runner)),
    }
    with Session(engine) as session, session.begin():
        session.add(User(handle="owner", source="on_demand", fetch_status="done",
                         fetched_at=datetime.now(UTC)))  # fmt: skip
    yield TestClient(app)
    app.dependency_overrides = {}


def test_everybody_can_run_code(visitor, engine, runner):
    response = visitor.post(ADDRESS, json={"code": "int main() {}", "input": "5"})
    assert (response.status_code, response.json()) == (200, GOOD)
    assert response.headers["cache-control"] == "no-store"
    assert runner.received == [{"code": "int main() {}", "input": "5"}]
    sign_in(engine, visitor, "owner")
    assert visitor.post(ADDRESS, json={"code": ""}).status_code == 200


def test_the_switch(visitor, settings, runner):
    assert visitor.get("/me").json()["visualizer"] is True
    settings.visualizer_enabled = False
    assert visitor.get("/me").json()["visualizer"] is False
    response = visitor.post(ADDRESS, json={"code": ""})
    assert (response.status_code, response.json()["code"]) == (503, "visualizer_off")
    assert runner.received == []


def test_limit_for_each_address(visitor, runner):
    for _ in range(limits.RUNS.count):
        assert visitor.post(ADDRESS, json={"code": ""}).status_code == 200
    response = visitor.post(ADDRESS, json={"code": ""})
    assert (response.status_code, response.json()["code"]) == (429, "too_many_requests")
    assert len(runner.received) == limits.RUNS.count
    somebody_else = TestClient(app, client=("203.0.113.7", 1234))
    assert somebody_else.post(ADDRESS, json={"code": ""}).status_code == 200


def test_limit_for_each_account(visitor, engine, monkeypatch):
    monkeypatch.setattr(limits.RUNS, "count", 2)
    sign_in(engine, visitor)
    codes = []
    for number in range(3):  # one account with a new address every time
        browser = TestClient(app, client=(f"203.0.113.{number}", 1234), cookies=visitor.cookies)
        codes.append(browser.post(ADDRESS, json={"code": ""}).status_code)
    assert codes == [200, 200, 429]


def test_a_busy_runner_does_not_use_up_the_limit(visitor, runner, monkeypatch):
    monkeypatch.setattr(limits.RUNS, "count", 1)
    runner.status, good, runner.answer = 429, runner.answer, b"{}"
    for _ in range(3):
        response = visitor.post(ADDRESS, json={"code": ""})
        assert (response.status_code, response.json()["code"]) == (429, "visualizer_busy")
    runner.status, runner.answer = 200, good
    assert visitor.post(ADDRESS, json={"code": ""}).status_code == 200


def test_no_database_connection_is_kept_during_a_run(visitor, runner, engine):
    in_use = []
    runner.while_running = lambda: in_use.append(engine.pool.checkedout())
    sign_in(engine, visitor)
    assert visitor.post(ADDRESS, json={"code": ""}).status_code == 200
    assert in_use == [0]


def test_size_limits(visitor, runner):
    assert visitor.post(ADDRESS, json={"code": "x" * 65_536}).status_code == 200
    for body in ({"code": "x" * 65_537}, {"code": "", "input": "é" * 40_000}):
        response = visitor.post(ADDRESS, json=body)
        assert (response.status_code, response.json()["code"]) == (413, "too_large")
    assert visitor.post(ADDRESS, json={"code": "x" * 1_100_000}).status_code == 413
    assert visitor.post("/me/proof", json={"handle": "x" * 1_100_000}).status_code == 413
    assert len(runner.received) == 1


def test_wrong_requests(visitor, runner):
    for body in (b"{}", b'{"code": 5}', b"nonsense", b'{"code": "\\ud800"}'):
        assert visitor.post(ADDRESS, content=body).status_code == 422
    assert runner.received == []


def changed(**changes):
    return json.dumps(GOOD | changes).encode()


@pytest.mark.parametrize("answer", [
    b"nonsense",
    b"[" * 100_000,  # would crash a simple parser
    b"{}",
    changed(status="hacked"),
    changed(extra=1),
    changed(message=None),
    changed(steps=[STEP] * 1001),
    changed(steps=[STEP | {"line": 0}]),
    changed(steps=[STEP | {"call": 2}]),
    changed(steps=[STEP | {"nodes": STEP["nodes"] * 51}]),
    changed(calls=[]),
    changed(calls=[MAIN, FIB | {"caller": 1}]),  # it would be its own caller
    changed(calls=[MAIN, FIB | {"caller": None}]),
    changed(calls=[FIB, FIB]),
    changed(calls=[MAIN] + [FIB] * 1000),
    changed(steps=[STEP | {"line": "3"}]),
    changed(steps=[STEP | {"variables": STEP["variables"] * 30}]),
    changed(steps=[STEP | {"variables": [STEP["variables"][0] | {"value": {"length": 1, "items": ["1"] * 101}}]}]),
    changed(output="x" * 70_000),
    b" " * (visualizer.MAX_ANSWER_BYTES + 1),
])  # fmt: skip
def test_strange_answers_are_refused(visitor, runner, answer):
    runner.answer = answer
    response = visitor.post(ADDRESS, json={"code": ""})
    assert (response.status_code, response.json()["code"]) == (503, "visualizer_unavailable")


def test_problems_of_the_runner(visitor, runner, caplog):
    runner.status, runner.answer = 503, b'{"message": "The visualizer image is missing."}'
    assert visitor.post(ADDRESS, json={"code": ""}).status_code == 503
    assert "image is missing" in caplog.text
    runner.answer = b"[]"
    assert visitor.post(ADDRESS, json={"code": ""}).status_code == 503

    def not_there():
        raise httpx2.ConnectError("no")

    runner.while_running = not_there
    assert visitor.post(ADDRESS, json={"code": ""}).status_code == 503
    assert "does not answer" in caplog.text


def test_the_code_is_never_logged(visitor, runner, caplog):
    caplog.set_level(logging.DEBUG)
    runner.answer = b'{"status": "SECRET"}'
    visitor.post(ADDRESS, json={"code": "SECRET", "input": "SECRET"})
    runner.answer = json.dumps(GOOD).encode()
    visitor.post(ADDRESS, json={"code": "SECRET", "input": "SECRET"})
    assert "visualizer" in caplog.text
    assert "SECRET" not in caplog.text
