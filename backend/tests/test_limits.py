"""How often one visitor may use the expensive parts."""

import threading
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request
from test_profile_api import FakeClient, api, change_user, codeforces  # noqa: F401

from app.api import limits
from app.api.access import Refused
from app.api.limits import Limit, visitor_address
from app.main import app


def test_limit_counts_each_key_and_forgets_after_a_while():
    clock = [0.0]
    limit = Limit(2, 60, "Too often.", now=lambda: clock[0])
    limit.take("a")
    clock[0] = 30
    limit.take("a")
    limit.take("b")
    with pytest.raises(Refused, match="Too often"):
        limit.take("a")
    clock[0] = 60  # the first use is a minute old
    limit.take("a")
    with pytest.raises(Refused):
        limit.take("a")
    limit.give_back("a")
    limit.take("a")
    clock[0] = 1000
    limit.take("c")
    assert set(limit.uses) == {"c"}  # the memory does not grow for ever


def test_simultaneous_uses_are_counted_correctly():
    limit, taken = Limit(50, 60, ""), []

    def use():
        for _ in range(20):
            try:
                limit.take("a")
                taken.append(1)
            except Refused:
                pass

    threads = [threading.Thread(target=use) for _ in range(8)]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    assert len(taken) == 50


def address(host):
    return visitor_address(Request({"type": "http", "client": (host, 1), "headers": []}))


def test_one_ipv6_connection_is_one_visitor():
    assert address("2001:db8:1:2::1") == address("2001:db8:1:2:ffff::9")
    assert address("2001:db8:1:2::1") != address("2001:db8:1:3::1")
    assert address("203.0.113.7") != address("203.0.113.8")


def test_only_new_users_count_as_lookups(api, engine, codeforces, monkeypatch):  # noqa: F811
    monkeypatch.setattr(limits.LOOKUPS, "count", 1)
    assert api.get("/users/tourist/summary").status_code == 200
    for _ in range(3):
        assert api.get("/users/tourist/summary").status_code == 200  # already stored
    refused = api.get("/users/somebody/summary")
    assert (refused.status_code, refused.json()["code"]) == (429, "too_many_requests")
    assert "somebody" not in codeforces.calls
    # Somebody else is not affected.
    change_user(engine, fetched_at=datetime.now(UTC) - timedelta(hours=25))
    assert TestClient(app, client=("203.0.113.7", 1)).get("/users/tourist/summary").is_success


def test_a_full_queue_refuses_at_once(api, codeforces):  # noqa: F811
    for _ in range(3):
        assert limits.waiting_for_codeforces.acquire(blocking=False)
    try:
        response = api.get("/users/tourist/summary")
        assert (response.status_code, response.json()["code"]) == (503, "codeforces_queue_full")
        assert codeforces.calls == []
    finally:
        for _ in range(3):
            limits.waiting_for_codeforces.release()
    assert api.get("/users/tourist/summary").status_code == 200


def test_a_failed_lookup_gives_its_place_back(api, codeforces):  # noqa: F811
    for _ in range(5):
        assert api.get("/users/not a handle/summary").status_code == 404
    codeforces.error = Exception("broken")
    for _ in range(5):
        with pytest.raises(Exception, match="broken"):
            api.get("/users/tourist/summary")
    codeforces.error = None
    assert api.get("/users/tourist/summary").status_code == 200
