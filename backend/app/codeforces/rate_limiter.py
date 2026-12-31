"""Keeps all Codeforces requests at least 2 seconds apart, across threads and processes.

How it works: one database row stores when the next request may start. Each caller locks the
row, takes the next free time slot, moves the stored time forward and commits. Only then does it
sleep until its slot. Because the row lives in PostgreSQL, every process that uses the same
database shares the limit.
"""

import time
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import Engine, func, select, update

from app.models import ApiRateLimit

# The rule is 2 seconds. The extra 0.1 covers small delays in waking up from sleep.
SECONDS_BETWEEN_REQUESTS = 2.1


class QueueTooLong(Exception):
    """So many requests are waiting that this one would take too long."""


class RateLimiter:
    def __init__(
        self,
        engine: Engine,
        interval: float = SECONDS_BETWEEN_REQUESTS,
        sleep: Callable[[float], None] = time.sleep,
        max_wait: float | None = None,
    ):
        self.engine = engine
        self.interval = interval
        self.sleep = sleep
        self.max_wait = max_wait  # in seconds. None: wait as long as it takes

    def wait(self) -> None:
        """Block until this caller may send one request."""
        seconds = self._reserve_slot()
        # The transaction is already committed here, so nobody waits on our lock as we sleep.
        self.sleep(seconds)

    def _reserve_slot(self) -> float:
        """Reserve the next free slot and return how many seconds away it is."""
        with self.engine.begin() as connection:
            next_free = connection.scalar(
                select(ApiRateLimit.next_request_at).where(ApiRateLimit.id == 1).with_for_update()
            )
            # Ask for the time only after we hold the lock. The database clock is used because
            # it is the one clock that all processes share.
            now = connection.scalar(select(func.clock_timestamp()))
            slot = max(now, next_free)
            if self.max_wait is not None and (slot - now).total_seconds() > self.max_wait:
                raise QueueTooLong  # nothing is saved, so no slot is lost
            connection.execute(
                update(ApiRateLimit)
                .where(ApiRateLimit.id == 1)
                .values(next_request_at=slot + timedelta(seconds=self.interval))
            )
        return (slot - now).total_seconds()
