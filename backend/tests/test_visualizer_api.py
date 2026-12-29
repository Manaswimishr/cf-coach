"""The visualizer endpoint, with a fake container. The real one is tested in visualizer/tests."""

import io
import json
import logging
import subprocess
import threading
from datetime import UTC, datetime

import pytest
from conftest import sign_in
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db import get_engine, get_session
from app.main import app
from app.models import User
from app.services import sandbox

ADDRESS = "/users/owner/visualizer"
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


class FakeDocker:
    """Takes the place of subprocess.Popen."""

    def __init__(self):
        self.answer, self.problem, self.exit_code = json.dumps(GOOD).encode(), b"", 0
        self.commands, self.received = [], []
        self.while_running = lambda: None

    def __call__(self, command, **options):
        self.commands.append(command)
        self.stdin, self.stdout, self.stderr = io.BytesIO(), self, io.BytesIO(self.problem)
        self.stdin.close = lambda: self.received.append(json.loads(self.stdin.getvalue()))
        return self

    def read(self, size):
        self.while_running()
        return self.answer[:size]

    def close(self):
        pass

    def wait(self):
        return self.exit_code

    poll = wait


@pytest.fixture
def docker(monkeypatch):
    fake = FakeDocker()
    monkeypatch.setattr(sandbox.subprocess, "Popen", fake)
    return fake


@pytest.fixture
def owner(engine, docker):
    """A browser that is signed in as the verified owner."""

    def session_for_test():
        with Session(engine) as session:
            yield session

    app.dependency_overrides = {get_engine: lambda: engine, get_session: session_for_test}
    with Session(engine) as session, session.begin():
        session.add(User(handle="owner", source="on_demand", fetch_status="done",
                         fetched_at=datetime.now(UTC)))  # fmt: skip
    api = TestClient(app)
    sign_in(engine, api, "owner")
    yield api
    app.dependency_overrides = {}


def test_run(owner, docker):
    response = owner.post(ADDRESS, json={"code": "int main() {}", "input": "5"})
    assert (response.status_code, response.json()) == (200, GOOD)
    assert response.headers["cache-control"] == "no-store"
    assert docker.received == [{"code": "int main() {}", "input": "5"}]


def test_every_limit_is_given_to_docker(owner, docker):
    owner.post(ADDRESS, json={"code": ""})
    [command] = docker.commands
    for option in ("--network=none", "--read-only", "--memory=512m", "--memory-swap=512m",
                   "--cpus=1", "--pids-limit=64", "--cap-drop=ALL", "--user=10001:10001",
                   "--security-opt=no-new-privileges", "--log-driver=none", "--rm"):  # fmt: skip
        assert option in command
    assert command[-1] == sandbox.IMAGE  # nothing after the image, so nothing from the user


def test_strangers_start_no_container(owner, engine, docker):
    owner.cookies.clear()
    assert owner.post(ADDRESS, json={"code": ""}).status_code == 401
    sign_in(engine, owner)  # nothing verified
    assert owner.post(ADDRESS, json={"code": ""}).status_code == 403
    assert docker.commands == []


def test_only_one_run_at_a_time(owner, docker):
    second = []
    docker.while_running = lambda: second.append(owner.post(ADDRESS, json={"code": ""}))
    assert owner.post(ADDRESS, json={"code": ""}).status_code == 200
    assert (second[0].status_code, second[0].json()["code"]) == (429, "visualizer_busy")
    assert len(docker.commands) == 1
    docker.while_running = lambda: None
    assert owner.post(ADDRESS, json={"code": ""}).status_code == 200


def test_a_failed_run_does_not_block_the_next_one(owner, docker):
    docker.answer = b""
    assert owner.post(ADDRESS, json={"code": ""}).status_code == 503
    docker.answer = json.dumps(GOOD).encode()
    assert owner.post(ADDRESS, json={"code": ""}).status_code == 200


def test_no_database_connection_is_kept_during_a_run(owner, docker, engine):
    in_use = []
    docker.while_running = lambda: in_use.append(engine.pool.checkedout())
    assert owner.post(ADDRESS, json={"code": ""}).status_code == 200
    assert in_use == [0]


def test_size_limits(owner, docker):
    assert owner.post(ADDRESS, json={"code": "x" * 65_536}).status_code == 200
    for body in ({"code": "x" * 65_537}, {"code": "", "input": "é" * 40_000}):
        response = owner.post(ADDRESS, json=body)
        assert (response.status_code, response.json()["code"]) == (413, "too_large")
    assert owner.post(ADDRESS, json={"code": "x" * 1_100_000}).status_code == 413
    owner.cookies.clear()  # strangers cannot fill our memory either
    assert owner.post("/me/proof", json={"handle": "x" * 1_100_000}).status_code == 413
    assert len(docker.commands) == 1


def test_wrong_requests(owner, docker):
    for body in (b"{}", b'{"code": 5}', b"nonsense", b'{"code": "\\ud800"}'):
        assert owner.post(ADDRESS, content=body).status_code == 422
    assert docker.commands == []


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
    b" " * (sandbox.MAX_ANSWER_BYTES + 1),
])  # fmt: skip
def test_strange_answers_are_refused(owner, docker, answer, monkeypatch):
    monkeypatch.setattr(sandbox, "remove_container", lambda name: None)
    docker.answer = answer
    response = owner.post(ADDRESS, json={"code": ""})
    assert (response.status_code, response.json()["code"]) == (503, "visualizer_unavailable")


def test_problems_of_docker(owner, docker, monkeypatch, caplog):
    docker.answer, docker.exit_code = b"", 137
    assert owner.post(ADDRESS, json={"code": ""}).json()["status"] == "memory_limit"
    docker.exit_code, docker.problem = 125, b"No such image"
    assert owner.post(ADDRESS, json={"code": ""}).status_code == 503

    def not_installed(*args, **options):
        raise FileNotFoundError

    monkeypatch.setattr(subprocess, "Popen", not_installed)
    assert owner.post(ADDRESS, json={"code": ""}).status_code == 503
    assert "The docker command was not found" in caplog.text


def test_the_code_is_never_logged(owner, docker, caplog):
    caplog.set_level(logging.DEBUG)
    docker.answer = b'{"status": "SECRET"}'
    owner.post(ADDRESS, json={"code": "SECRET", "input": "SECRET"})
    docker.answer = json.dumps(GOOD).encode()
    owner.post(ADDRESS, json={"code": "SECRET", "input": "SECRET"})
    assert "visualizer" in caplog.text
    assert "SECRET" not in caplog.text


def test_threads_are_finished(owner, docker):
    before = threading.active_count()
    owner.post(ADDRESS, json={"code": ""})
    assert threading.active_count() <= before  # the timer is gone
