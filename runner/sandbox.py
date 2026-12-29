"""Runs a stranger's C++ code in a Docker container that can do almost nothing.

Everything that protects the computer is in this file. What happens inside the container is in
/visualizer. The answer comes from a container in which foreign code ran, so it is not trusted: its
size is limited here, and the backend checks its content before use.
"""

import json
import os
import subprocess
import threading
import uuid

IMAGE = "cf-coach-visualizer"
WHOLE_RUN_SECONDS = 25
MAX_INPUT_BYTES = 64 * 1024  # for the code and for the input of the program
MAX_ANSWER_BYTES = 4 * 1024 * 1024
# "runsc" is gVisor: the program then talks to a second, small kernel instead of the real one. The
# server uses it. Empty means the normal runtime of Docker, for your own code on your own computer.
RUNTIME = os.environ.get("SANDBOX_RUNTIME", "")

LIMITS = [
    "--network=none",
    "--read-only",  # the disk
    # The only two places to write. They are in memory and disappear with the container.
    "--tmpfs=/work:rw,exec,nosuid,nodev,size=64m,mode=1777",
    "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777",
    "--memory=512m",
    "--memory-swap=512m",  # memory and swap together, so there is no swap
    "--cpus=1",
    "--pids-limit=64",  # processes
    "--cap-drop=ALL",  # no special rights of the administrator
    "--security-opt=no-new-privileges",  # and no way to get them
    "--user=10001:10001",
    "--log-driver=none",  # Docker would save the answer, with the user's data, on our disk
]


# One container at a time, because each may use 512 MB.
one_at_a_time = threading.Lock()


class SandboxError(Exception):
    """The code could not be run, or the container gave an answer that we do not accept."""


class SandboxBusy(Exception):
    """Another run has not finished yet."""


class TooLarge(Exception):
    """The code or its input is too long."""


def run_code(code: str, program_input: str = "") -> bytes:
    """Compile and record a program. Returns the unchecked JSON answer of the container."""
    for text in (code, program_input):
        if len(text.encode()) > MAX_INPUT_BYTES:
            raise TooLarge("The code and the input can have at most 64 KB each.")
    # Do not wait for the other run: waiting requests would pile up.
    if not one_at_a_time.acquire(blocking=False):
        raise SandboxBusy("Another program is running right now. Try again in a few seconds.")
    try:
        return run_container(code, program_input)
    finally:
        one_at_a_time.release()


def run_container(code: str, program_input: str) -> bytes:
    name = f"cf-coach-run-{uuid.uuid4().hex}"
    command = ["docker", "run", "--rm", "--interactive", "--pull=never", f"--name={name}"]
    if RUNTIME:
        command.append(f"--runtime={RUNTIME}")
    try:
        process = subprocess.Popen(
            [*command, *LIMITS, IMAGE],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except FileNotFoundError as error:
        raise SandboxError(
            "The docker command was not found. If Docker is installed, close all terminals and "
            "VS Code windows and open them again."
        ) from error

    timed_out = threading.Event()

    def stop() -> None:
        # In this order: Docker cannot remove a container while its output waits for a reader.
        process.kill()
        remove_container(name)

    def stop_late_run() -> None:
        timed_out.set()
        stop()

    timer = threading.Timer(WHOLE_RUN_SECONDS, stop_late_run)
    timer.start()
    try:
        try:
            process.stdin.write(json.dumps({"code": code, "input": program_input}).encode())
            process.stdin.close()
        except OSError:
            pass  # Docker stopped before it read everything. The reason is in its error text
        # Never read without a limit: a hostile program could send data until our memory is full.
        answer = process.stdout.read(MAX_ANSWER_BYTES + 1)
        if len(answer) > MAX_ANSWER_BYTES:
            raise SandboxError("The answer of the container is too large.")
        problem = process.stderr.read(2000).decode(errors="replace")
        exit_code = process.wait()
    finally:
        timer.cancel()
        timer.join()  # if it is just stopping the run, wait until that is done
        if process.poll() is None:  # we left early
            stop()
        process.stdout.close()
        process.stderr.close()
        process.wait()

    if timed_out.is_set():
        return failed("time_limit", "Stopped, because the run took too long.")
    if "No such image" in problem:
        raise SandboxError("The visualizer image is missing. Build it first.")
    if exit_code == 137:  # killed by Linux
        return failed("memory_limit", "Stopped because the program used too much memory.")
    if not answer and problem.strip():
        raise SandboxError(f"No answer. Is Docker running? {problem.strip()!r}")
    if not answer:
        # Docker has no complaint, so the program did it. In gVisor, too many processes end the
        # whole container.
        return failed(
            "tracer_error",
            "The program broke its own recording, for example by starting too many processes.",
        )
    return answer


def failed(status: str, message: str) -> bytes:
    """An answer without steps, in the same format as the container uses."""
    answer = {"status": status, "message": message, "calls": [], "steps": [], "output": ""}
    return json.dumps(answer).encode()


def remove_container(name: str) -> None:
    subprocess.run(["docker", "rm", "--force", name], capture_output=True, check=False)
