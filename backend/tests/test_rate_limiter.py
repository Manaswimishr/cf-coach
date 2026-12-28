import time
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import create_engine, select

from app.codeforces.rate_limiter import SECONDS_BETWEEN_REQUESTS, RateLimiter
from app.models import ApiRateLimit


def test_real_interval_is_at_least_two_seconds():
    assert SECONDS_BETWEEN_REQUESTS >= 2


def test_first_call_does_not_wait_and_later_calls_queue_up(engine):
    waits = []
    limiter = RateLimiter(engine, interval=100, sleep=waits.append)
    for _ in range(3):
        limiter.wait()
    assert waits[0] == 0
    assert 99 < waits[1] <= 100
    assert 199 < waits[2] <= 200


def test_concurrent_callers_with_separate_connections_stay_apart(engine):
    # Each thread gets its own engine, just as the backend and the collector would.
    interval = 0.2

    def call(_):
        own_engine = create_engine(engine.url)
        RateLimiter(own_engine, interval=interval).wait()
        started_at = time.monotonic()
        own_engine.dispose()
        return started_at

    with ThreadPoolExecutor(8) as pool:
        starts = sorted(pool.map(call, range(8)))

    gaps = [later - earlier for earlier, later in zip(starts, starts[1:])]
    assert min(gaps) > interval - 0.05  # allow for small delays when threads wake up
    assert starts[-1] - starts[0] > 7 * interval - 0.05


def test_row_lock_is_released_before_sleeping(engine):
    locked_by_us = []

    def fake_sleep(_seconds):
        # NOWAIT raises an error if anybody still holds the lock.
        with engine.begin() as connection:
            locked_by_us.append(
                connection.scalar(select(ApiRateLimit.id).with_for_update(nowait=True))
            )

    RateLimiter(engine, sleep=fake_sleep).wait()
    assert locked_by_us == [1]
