"""What is different when the app runs on Vercel."""

import json
import runpy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from packaging.requirements import Requirement
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.api import limits
from app.codeforces.client import CodeforcesClient, CodeforcesUnavailable
from app.codeforces.rate_limiter import RateLimiter
from app.config import Settings
from app.db import get_session, make_engine
from app.main import app

ROOT = Path(__file__).resolve().parents[2]
ONLINE = "postgresql://me:p%40ss@db.example.com/coach?sslmode=require"


@pytest.fixture
def client(engine, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")  # the entry point sets it too, and this undoes it afterwards
    app.dependency_overrides[get_session] = lambda: Session(engine)
    yield TestClient(runpy.run_path(str(ROOT / "api" / "index.py"))["app"])
    app.dependency_overrides = {}


@pytest.mark.parametrize("address", ["/api/me", "/api/index?address=me"])
def test_both_ways_in_which_vercel_can_ask(client, address):
    assert client.get(address).json()["account"] is None


def test_private_data_stays_private_behind_the_entry_point(client):
    for address in ("/api/users/a/topics", "/api/index?address=users/a/topics"):
        assert client.get(address).status_code == 401
    assert client.get("/api/openapi.json").status_code == 404


def test_one_address_is_enough_for_the_database():
    settings = Settings(_env_file=None, DATABASE_URL=ONLINE)
    url = settings.database_url
    assert (url.drivername, url.host, url.password) == ("postgresql+psycopg", "db.example.com", "p@ss")
    assert url.query["sslmode"] == "require"
    assert "p%40ss" not in repr(settings)
    make_engine(url).dispose()  # connects only on first use


def test_a_missing_database_is_explained(monkeypatch):
    for name in ("USER", "PASSWORD", "DB"):
        monkeypatch.delenv(f"POSTGRES_{name}", raising=False)
    with pytest.raises(ValueError, match="Copy .env.example"):
        Settings(_env_file=None)


def test_the_address_of_a_visitor_comes_from_vercel(monkeypatch):
    request = Request({"type": "http", "client": ("10.0.0.1", 1),
                       "headers": [(b"x-real-ip", b"203.0.113.7")]})  # fmt: skip
    assert limits.visitor_address(request) == "10.0.0.1"  # elsewhere, anybody could write it
    monkeypatch.setattr(limits, "ON_VERCEL", True)
    assert limits.visitor_address(request) == "203.0.113.7"


def test_a_visitor_does_not_wait_for_ever(engine):
    waits = []
    limiter = RateLimiter(engine, interval=8, sleep=waits.append, max_wait=20)
    for _ in range(3):
        limiter.wait()  # 0, 8 and 16 seconds
    with pytest.raises(CodeforcesUnavailable, match="waiting"):
        CodeforcesClient(limiter, max_attempts=2).get_problemset()
    RateLimiter(engine, sleep=waits.append).wait()
    assert 23 < waits[-1] <= 24  # the refused one did not take a slot


def test_the_security_headers_are_the_same_as_on_a_server():
    config = json.loads((ROOT / "vercel.json").read_text())
    headers = {h["key"]: h["value"] for h in config["headers"][0]["headers"]}
    caddy = (ROOT / "frontend" / "Caddyfile").read_text()
    for name, value in headers.items():
        assert f"{name} \"{value}\"" in caddy or f"{name} {value}" in caddy, name


def test_vercel_installs_the_same_packages():
    def packages(file):
        lines = (ROOT / file).read_text().splitlines()
        found = [Requirement(line) for line in lines if line and not line.startswith("#")]
        return {package.name: package for package in found}

    everywhere, vercel = packages("backend/requirements.txt"), packages("requirements.txt")
    assert set(everywhere) - set(vercel) == {"uvicorn", "alembic"}
    assert set(vercel) <= set(everywhere)
    for name, package in vercel.items():
        assert package.extras == everywhere[name].extras
        pinned = [part.version for part in package.specifier if part.operator == "=="]
        same = package.specifier == everywhere[name].specifier
        assert same or everywhere[name].specifier.contains(pinned[0]), name
