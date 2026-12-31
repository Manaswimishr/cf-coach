"""The only place in the project that talks to the Codeforces API."""

import logging
import time
from collections.abc import Callable
from typing import Any

import httpx2
from pydantic import TypeAdapter, ValidationError

from app.codeforces.rate_limiter import QueueTooLong, RateLimiter
from app.codeforces.schemas import ApiProblemset, ApiRatedUser, ApiRatingChange, ApiSubmission

logger = logging.getLogger(__name__)

BASE_URL = "https://codeforces.com/api/"


class CodeforcesError(Exception):
    """Base class for errors from this client."""


class HandleNotFound(CodeforcesError):
    """The handle does not exist. Retrying cannot help."""


class CodeforcesUnavailable(CodeforcesError):
    """The API kept failing, even after retries."""


class UnexpectedData(CodeforcesError):
    """The API answered, but not in the format we expect."""


class TemporaryFailure(Exception):
    """One request failed in a way that may work next time. Used only inside this file."""


def parse(expected_type: Any, data: Any) -> Any:
    """Check API data against our schema and turn it into Python objects."""
    try:
        return TypeAdapter(expected_type).validate_python(data)
    except ValidationError as error:
        first = error.errors()[0]
        raise UnexpectedData(f"{first['loc']}: {first['msg']}") from error


class CodeforcesClient:
    def __init__(
        self,
        rate_limiter: RateLimiter,
        http: httpx2.Client | None = None,
        max_attempts: int = 5,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.rate_limiter = rate_limiter
        # Some responses are over 10 MB, so allow a slow connection a full minute.
        self.http = http or httpx2.Client(timeout=60)
        self.max_attempts = max_attempts
        self.sleep = sleep

    def get_rated_users(self) -> list[ApiRatedUser]:
        """Everyone who took part in a rated contest in the last month."""
        result = self._call("user.ratedList", activeOnly="true")
        return parse(list[ApiRatedUser], result)

    def get_problemset(self) -> ApiProblemset:
        return parse(ApiProblemset, self._call("problemset.problems"))

    def get_submissions(self, handle: str) -> list[ApiSubmission]:
        result = self._call("user.status", handle=handle)
        return parse(list[ApiSubmission], result)

    def get_recent_submissions(self, handle: str, count: int) -> list[ApiSubmission]:
        """Only the newest submissions, newest first."""
        result = self._call("user.status", handle=handle, **{"from": "1", "count": str(count)})
        return parse(list[ApiSubmission], result)

    def get_rating_changes(self, handle: str) -> list[ApiRatingChange]:
        result = self._call("user.rating", handle=handle)
        return parse(list[ApiRatingChange], result)

    def _call(self, method: str, **params: str) -> Any:
        """Call one API method, retrying temporary failures after 5, 10, 20 and 40 seconds."""
        for attempt in range(1, self.max_attempts + 1):
            # Inside the loop, so that retries obey the rate limit too.
            try:
                self.rate_limiter.wait()
            except QueueTooLong as error:
                raise CodeforcesUnavailable("Too many requests are waiting.") from error
            try:
                return self._send_once(method, params)
            except TemporaryFailure as error:
                if attempt == self.max_attempts:
                    raise CodeforcesUnavailable(
                        f"{method} failed {attempt} times. Last error: {error}"
                    ) from error
                delay = 5 * 2 ** (attempt - 1)
                logger.warning("%s: %s. Retrying in %d s.", method, error, delay)
                self.sleep(delay)

    def _send_once(self, method: str, params: dict[str, str]) -> Any:
        try:
            response = self.http.get(BASE_URL + method, params=params)
        except httpx2.HTTPError as error:  # includes timeouts and dropped connections
            raise TemporaryFailure(f"{type(error).__name__}: {error}") from error

        # API errors are JSON even with HTTP status 400, so look at the body, not the status.
        # Server errors and Cloudflare pages are HTML, which is not valid JSON.
        try:
            body = response.json()
            status = body["status"]
        except (ValueError, KeyError, TypeError) as error:
            raise TemporaryFailure(f"HTTP {response.status_code} without API data") from error

        if status == "OK":
            return body["result"]

        comment = body.get("comment", "no comment")
        if "handle" in params and "not found" in comment:
            raise HandleNotFound(comment)
        # Everything else, including "Call limit exceeded", may work later.
        raise TemporaryFailure(comment)
