"""Asks the code runner to record a program, and checks the answer.

The backend itself cannot start containers: it has no access to Docker. See /runner.
"""

import json

import httpx2
from pydantic import ValidationError

from app.services.recording import Recording

MAX_TEXT_BYTES = 64 * 1024  # for the code and for its input. The runner has the same limit
MAX_ANSWER_BYTES = 4 * 1024 * 1024


class TooLarge(Exception):
    """The code or its input is too long."""


class RunnerBusy(Exception):
    """Another program is running right now."""


class RunnerFailed(Exception):
    """The runner is not there, or it gave an answer that we do not accept."""


def record(http: httpx2.Client, runner_url: str, code: str, program_input: str) -> Recording:
    for text in (code, program_input):
        if len(text.encode()) > MAX_TEXT_BYTES:
            raise TooLarge("The code and the input can have at most 64 KB each.")
    try:
        with http.stream(
            "POST", runner_url, json={"code": code, "input": program_input}
        ) as response:
            answer = b""
            for part in response.iter_bytes():
                answer += part
                if len(answer) > MAX_ANSWER_BYTES:
                    raise RunnerFailed("The answer is too large.")
    except httpx2.HTTPError as error:
        raise RunnerFailed(f"The code runner does not answer: {type(error).__name__}") from error
    if response.status_code == 429:
        raise RunnerBusy("Another program is running right now. Try again in a few seconds.")
    if response.status_code != 200:
        raise RunnerFailed(reason(answer))
    try:
        # A stranger's code ran next to the program that wrote this, so trust nothing in it.
        return Recording.model_validate_json(answer)
    except ValidationError:
        # Without the details of the ValidationError, because they quote the visitor's data.
        raise RunnerFailed(
            "The answer is not a recording. After an update, build the visualizer image again."
        ) from None


def reason(answer: bytes) -> str:
    try:
        return str(json.loads(answer)["message"])[:500]
    except (ValueError, KeyError, TypeError, RecursionError):
        return "The code runner gave an unknown answer."
