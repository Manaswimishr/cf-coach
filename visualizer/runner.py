"""The first program inside the container: compile, record, print one JSON answer.

It reads {"code": ..., "input": ...} from standard input. The limits here are for good messages.
The limits that protect the computer are in backend/app/services/sandbox.py, outside the container,
because the user's program could attack everything in here.
"""

import json
import os
import signal
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
WORK = Path("/work")  # the user's files. The program may fill this folder
PRIVATE = Path("/tmp")  # another folder, so that a full /work does not stop the recording
COMPILE_SECONDS = 10
TRACE_SECONDS = 10
MAX_OUTPUT_BYTES = 64 * 1024
MAX_COMPILER_TEXT = 10_000

MESSAGES = {
    "finished": "The program finished.",
    "step_limit": "Stopped after 1,000 steps. Try a smaller input.",
    "trace_limit": "Stopped because the recording became too large. Try smaller arrays.",
    "output_limit": "Stopped because the program printed more than 64 KB.",
    "memory_limit": "Stopped because the program used too much memory.",
    "time_limit": "Stopped after 10 seconds. A loop that stays on one line is slow to record: spread "
    "its body over several lines.",
}
SIGNALS = {
    "SIGSEGV": "it used memory that does not belong to it, for example a wrong index or pointer",
    "SIGFPE": "impossible calculation, for example a division by zero",
    "SIGABRT": "it stopped itself, for example after an uncaught exception or a failed assert",
}


def run(command, seconds, output_path, **options):
    """Run a command with a time limit. Returns its exit code, or None if the time was over."""
    with open(output_path, "wb") as output:
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,  # its own group, so that we can stop its children too
            **options,
        )
        try:
            return process.wait(seconds)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            return None


def compile_code(code):
    """Returns None if it worked, or the messages of the compiler."""
    (WORK / "main.cpp").write_text(code, encoding="utf-8")
    log = PRIVATE / "compiler.txt"
    exit_code = run(
        # -g: keep names and line numbers. -O0: do not change the order of the lines.
        ["g++", "-std=gnu++20", "-g", "-O0", "-fmax-errors=20", "main.cpp",
         str(HERE / "setup.o"), "-o", "program"],
        COMPILE_SECONDS, log, cwd=WORK,
    )  # fmt: skip
    if exit_code == 0:
        return None
    if exit_code is None:
        return "Compiling took more than 10 seconds."
    with open(log, encoding="utf-8", errors="replace") as file:
        return file.read(MAX_COMPILER_TEXT)


def record(input_text):
    """Run the program in GDB. Returns the calls, the steps and how it ended."""
    trace, output, input_file = PRIVATE / "trace.jsonl", WORK / "output.txt", WORK / "input.txt"
    input_file.write_text(input_text, encoding="utf-8")
    exit_code = run(
        ["gdb", "--batch", "--nx", "-x", str(HERE / "tracer.py"), "./program"],
        TRACE_SECONDS, PRIVATE / "gdb.txt", cwd=WORK,
        env=os.environ
        | {"TRACE_FILE": str(trace), "OUTPUT_FILE": str(output), "INPUT_FILE": str(input_file)},
    )  # fmt: skip

    lines = trace.read_text(encoding="utf-8").splitlines(keepends=True) if trace.exists() else []
    # A line without its end was being written when the time was over.
    calls, steps, end = [], [], {"end": "tracer_error"}
    for entry in (json.loads(line) for line in lines if line.endswith("\n")):
        if "line" in entry:
            steps.append(entry)
        elif "function" in entry:
            calls.append(entry | {"result": None})
        elif "ended" in entry:
            calls[entry["ended"]]["result"] = entry["result"]
        else:
            end = entry
    if exit_code is None:
        end = {"end": "time_limit"}

    printed = b""
    if output.exists():
        with open(output, "rb") as file:
            printed = file.read(MAX_OUTPUT_BYTES)
    for step in steps:  # characters are easier for the page than bytes
        until_now = printed[: step.pop("output_bytes")]
        step["output_length"] = len(until_now.decode("utf-8", errors="ignore"))
    return calls, steps, end, printed.decode("utf-8", errors="ignore")


def describe(end, steps):
    line = steps[-1]["line"] if steps else None
    if end["end"] == "crashed":
        name = end["signal"]
        where = f" at line {line}" if line else ""
        return f"The program crashed{where} ({name}): {SIGNALS.get(name, 'stopped by a signal')}."
    if end["end"] == "finished" and end["exit_code"] != 0:
        return f"The program finished with exit code {end['exit_code']}."
    if end["end"] == "time_limit" and line:
        return f"{MESSAGES['time_limit']} The last line was {line}."
    return MESSAGES.get(end["end"], "The recording failed.")


def main():
    request = json.load(sys.stdin)
    problem = compile_code(request["code"])
    if problem is not None:
        answer = {"status": "compile_error", "message": problem, "calls": [], "steps": [],
                  "output": ""}  # fmt: skip
    else:
        calls, steps, end, output = record(request["input"])
        answer = {
            "status": end["end"],
            "message": describe(end, steps),
            "calls": calls,
            "steps": steps,
            "output": output,
        }
    json.dump(answer, sys.stdout)


main()
