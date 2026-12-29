"""The code runner: the program that may use Docker. Here with a fake Docker, but real HTTP."""

import io
import json
import subprocess
import threading
from http.server import ThreadingHTTPServer

import httpx2
import pytest
import sandbox
import server

GOOD = b'{"any": "answer"}'


class FakeDocker:
    """Takes the place of subprocess.Popen."""

    def __init__(self):
        self.answer, self.problem, self.exit_code = GOOD, b"", 0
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
    monkeypatch.setattr(sandbox, "remove_container", lambda name: None)
    return fake


@pytest.fixture
def runner(docker):
    """The real server on a free port."""
    http_server = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=http_server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{http_server.server_port}"
    with httpx2.Client(base_url=address, trust_env=False) as client:
        yield client
    http_server.shutdown()
    http_server.server_close()


def run(runner, code="int main() {}", program_input=""):
    return runner.post("/", json={"code": code, "input": program_input})


def test_run(runner, docker):
    response = run(runner, "int main() {}", "5")
    assert (response.status_code, response.content) == (200, GOOD)
    assert docker.received == [{"code": "int main() {}", "input": "5"}]
    assert runner.get("/").json() == {"status": "ok"}


def test_every_limit_is_given_to_docker(runner, docker, monkeypatch):
    run(runner)
    monkeypatch.setattr(sandbox, "RUNTIME", "runsc")
    run(runner)
    for command in docker.commands:
        for option in ("--network=none", "--read-only", "--memory=512m", "--memory-swap=512m",
                       "--cpus=1", "--pids-limit=64", "--cap-drop=ALL", "--user=10001:10001",
                       "--security-opt=no-new-privileges", "--log-driver=none", "--rm"):  # fmt: skip
            assert option in command
        assert command[-1] == sandbox.IMAGE  # nothing after the image, so nothing from the user
    normal, with_gvisor = docker.commands
    assert "--runtime=runsc" in with_gvisor
    assert not any(option.startswith("--runtime") for option in normal)


def test_only_one_run_at_a_time(runner, docker):
    second = []
    docker.while_running = lambda: second.append(run(runner))
    assert run(runner).status_code == 200
    assert second[0].status_code == 429
    assert len(docker.commands) == 1
    docker.while_running = lambda: None
    assert run(runner).status_code == 200


def test_problems_do_not_block_the_next_run(runner, docker):
    docker.answer, docker.problem = b"", b"No such image"
    assert run(runner).status_code == 503
    docker.problem = b"cannot connect"
    assert "Is Docker running" in run(runner).json()["message"]
    docker.problem, docker.exit_code = b"", 2
    assert run(runner).json()["status"] == "tracer_error"
    docker.exit_code = 137
    assert run(runner).json()["status"] == "memory_limit"
    docker.answer, docker.exit_code = b" " * (sandbox.MAX_ANSWER_BYTES + 1), 0
    assert run(runner).status_code == 503
    docker.answer = GOOD
    assert run(runner).status_code == 200


def test_docker_is_not_installed(runner, monkeypatch):
    def not_installed(*args, **options):
        raise FileNotFoundError

    monkeypatch.setattr(subprocess, "Popen", not_installed)
    assert "docker command was not found" in run(runner).json()["message"]


def test_wrong_requests_start_no_container(runner, docker):
    headers = {"Content-Type": "application/json"}
    for body in (b"", b"{}", b'{"code": 5, "input": ""}', b"nonsense", b"[1]", b"[" * 100_000):
        assert runner.post("/", content=body, headers=headers).status_code == 422
    assert run(runner, "x" * 65_537).status_code == 413
    assert run(runner, "", "é" * 40_000).status_code == 413
    assert docker.commands == []


def test_other_websites_cannot_use_it(runner, docker):
    """A page can send plain text to 127.0.0.1 without asking, but not JSON."""
    body = b'{"code": "", "input": ""}'
    assert runner.post("/", content=body, headers={"Content-Type": "text/plain"}).status_code == 415
    assert runner.options("/").status_code == 501  # so the browser may not send JSON either
    assert docker.commands == []


def test_threads_are_finished(docker):
    before = threading.active_count()
    sandbox.run_code("")
    assert threading.active_count() <= before  # the timer is gone


def test_the_code_is_never_printed(runner, docker, capfd):
    docker.answer = b""
    run(runner, "SECRET", "SECRET")
    runner.post("/", content=b"SECRET", headers={"Content-Type": "application/json"})
    printed = capfd.readouterr()
    assert "SECRET" not in printed.out + printed.err
