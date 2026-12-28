import httpx2
import pytest

from app.codeforces.client import (
    CodeforcesClient,
    CodeforcesUnavailable,
    HandleNotFound,
    UnexpectedData,
)

OK = httpx2.Response(200, json={"status": "OK", "result": []})
LIMIT = httpx2.Response(400, json={"status": "FAILED", "comment": "Call limit exceeded"})
NOT_FOUND = httpx2.Response(
    400, json={"status": "FAILED", "comment": "handle: User with handle nobody not found"}
)
HTML_ERROR = httpx2.Response(502, text="<html>Bad gateway</html>")


class FakeLimiter:
    calls = 0

    def wait(self):
        self.calls += 1


def make_client(*answers):
    """A client that receives these answers in order, without any network."""
    remaining = list(answers)

    def handler(request):
        answer = remaining.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    sleeps = []
    client = CodeforcesClient(
        FakeLimiter(),
        http=httpx2.Client(transport=httpx2.MockTransport(handler)),
        sleep=sleeps.append,
    )
    return client, sleeps


@pytest.mark.parametrize(
    "problem", [LIMIT, HTML_ERROR, httpx2.ReadTimeout("slow"), httpx2.ConnectError("down")]
)
def test_temporary_failure_is_retried_and_obeys_the_rate_limit(problem):
    client, sleeps = make_client(problem, OK)
    assert client.get_submissions("someone") == []
    assert sleeps == [5]
    assert client.rate_limiter.calls == 2


def test_gives_up_after_five_attempts_with_growing_delays():
    client, sleeps = make_client(*[LIMIT] * 5)
    with pytest.raises(CodeforcesUnavailable, match="Call limit exceeded"):
        client.get_submissions("someone")
    assert sleeps == [5, 10, 20, 40]


def test_unknown_handle_is_not_retried():
    client, sleeps = make_client(NOT_FOUND)
    with pytest.raises(HandleNotFound):
        client.get_submissions("nobody")
    assert sleeps == []
    assert client.rate_limiter.calls == 1


def test_data_in_an_unexpected_format_is_reported():
    client, _ = make_client(httpx2.Response(200, json={"status": "OK", "result": [{"id": 1}]}))
    with pytest.raises(UnexpectedData):
        client.get_submissions("someone")
