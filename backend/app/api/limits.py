"""How often one visitor may use the expensive parts of the app.

The counts are in the memory of this backend process, so a restart forgets them, and no address of a
visitor is ever stored. Vercel may run several copies of the backend, and each counts for itself. There
these limits only slow one visitor down. What protects Codeforces is the rate limiter in the database,
which all copies share.
"""

import ipaddress
import threading
import time
from collections import deque
from collections.abc import Callable, Hashable, Iterator
from contextlib import AbstractContextManager, contextmanager

from fastapi import Request

from app.api.access import Refused
from app.config import ON_VERCEL

HOUR = 60 * 60


class Limit:
    """At most `count` uses in `seconds`, for each key."""

    def __init__(
        self, count: int, seconds: float, message: str, now: Callable[[], float] = time.monotonic
    ):
        self.count, self.seconds, self.message, self.now = count, seconds, message, now
        self.uses: dict[Hashable, deque[float]] = {}
        self.lock = threading.Lock()

    def take(self, key: Hashable) -> None:
        """Count one use, or refuse it."""
        with self.lock:
            self.forget_old_uses()
            uses = self.uses.setdefault(key, deque())
            if len(uses) >= self.count:
                raise Refused(429, "too_many_requests", self.message)
            uses.append(self.now())

    def give_back(self, key: Hashable) -> None:
        """The last use did not happen after all."""
        with self.lock:
            if self.uses.get(key):
                self.uses[key].pop()

    def forget_old_uses(self) -> None:
        # Looks at every key, also those of visitors who never come back. There are few.
        oldest = self.now() - self.seconds
        for key, uses in list(self.uses.items()):
            while uses and uses[0] <= oldest:
                uses.popleft()
            if not uses:
                del self.uses[key]


RUNS = Limit(60, HOUR, "You have run 60 programs in the last hour. Please try again later.")
LOOKUPS = Limit(20, HOUR, "You have looked up 20 new users in the last hour. Please try again later.")
# Proving a handle asks Codeforces too. The key is the account.
PROOFS = Limit(30, HOUR, "You have tried to verify a handle very often. Please try again in an hour.")

# Every download waits for our turn at Codeforces, two seconds for each request. More visitors than
# this get an answer at once, instead of blocking the backend for everybody.
waiting_for_codeforces = threading.BoundedSemaphore(3)


def visitor_address(request: Request) -> str:
    """The visitor's IP address. Behind our web server, uvicorn reads it from X-Forwarded-For."""
    host = request.client.host if request.client else ""
    if ON_VERCEL:  # it always writes this header itself, so a visitor cannot invent an address
        host = request.headers.get("x-real-ip", "")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host
    if address.version == 6:
        # One internet connection has a whole /64 network of addresses, not only one.
        return str(ipaddress.ip_network((address, 64), strict=False))
    return host


def lookup_guard(request: Request) -> AbstractContextManager[None]:
    """Goes around everything that asks Codeforces. Users we already know are not counted."""
    return guard_lookup(visitor_address(request))


@contextmanager
def guard_lookup(address: str) -> Iterator[None]:
    if not waiting_for_codeforces.acquire(blocking=False):
        raise Refused(503, "codeforces_queue_full", "Many people are looking up users right now. "
                      "Please try again in half a minute.")  # fmt: skip
    try:
        LOOKUPS.take(address)
        yield
    finally:
        waiting_for_codeforces.release()
