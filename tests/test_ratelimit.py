"""Tests for PLAN task 20: rate limiter (concurrency, pacing, retry/backoff)."""

import asyncio
import time

import pytest

from fbd import ratelimit
from fbd.ratelimit import RateLimiter, guarded, is_retryable


@pytest.fixture(autouse=True)
def _reset_pacing():
    """Reset the module-level rate pacing before each test."""
    ratelimit._next_allowed = 0.0
    yield


class StatusError(Exception):
    """Exception carrying an HTTP ``status`` attribute."""

    def __init__(self, status=None, message="http error"):
        super().__init__(message)
        self.status = status


class BadRequestError(Exception):
    """Exception with a non-retryable status (400)."""

    def __init__(self):
        super().__init__("bad request")
        self.status = 400


class RetryableHTTP429(Exception):
    """Exception with a retryable status (429)."""

    def __init__(self):
        super().__init__("too many requests")
        self.status = 429


def test_is_retryable_retryable_statuses():
    for status in (403, 429, 500, 502, 503, 504):
        assert is_retryable(StatusError(status)) is True


def test_is_retryable_non_retryable_statuses():
    assert is_retryable(StatusError(400)) is False
    assert is_retryable(StatusError(404)) is False
    assert is_retryable(StatusError(None)) is False


def test_is_retryable_missing_status():
    assert is_retryable(ValueError("no status attribute")) is False


def test_guarded_success_passes_value_through():
    async def fetch():
        return {"ok": True}

    async def main():
        return await guarded(fetch)

    assert asyncio.run(main()) == {"ok": True}


def test_guarded_respects_sem_concurrency():
    sem = asyncio.Semaphore(1)
    release = asyncio.Event()
    started = set()
    state = {"active": 0, "max_active": 0}

    def make_fetch(idx):
        async def fetch():
            state["active"] += 1
            state["max_active"] = max(state["max_active"], state["active"])
            started.add(idx)
            await release.wait()
            state["active"] -= 1
            return idx

        return fetch

    async def main():
        tasks = [
            asyncio.create_task(guarded(make_fetch(i), sem=sem, rate=float("inf")))
            for i in range(3)
        ]
        # Let the scheduled tasks run until the first fetch blocks.
        for _ in range(100):
            if started:
                break
            await asyncio.sleep(0)
        # With sem=1 only one fetch may be in flight at a time.
        assert len(started) == 1
        release.set()
        return await asyncio.gather(*tasks)

    results = asyncio.run(main())
    assert sorted(results) == [0, 1, 2]
    assert state["max_active"] == 1


def test_rate_pacing_respects_rate():
    async def fetch_a():
        return "a"

    async def fetch_b():
        return "b"

    async def main():
        first = await guarded(fetch_a, rate=2.0)
        second = await guarded(fetch_b, rate=2.0)
        return first, second

    start = time.monotonic()
    result = asyncio.run(main())
    elapsed = time.monotonic() - start
    assert result == ("a", "b")
    # rate=2.0 -> one request per 0.5s interval; the second request
    # must wait for the first one's slot.
    assert elapsed >= 0.5 - 0.1


def test_retry_backoff_retries_exactly_max_times_then_raises(monkeypatch):
    monkeypatch.setattr(ratelimit, "MAX_RETRIES", 2)

    delays = []

    async def fake_sleep(delay):
        delays.append(delay)

    monkeypatch.setattr(ratelimit.asyncio, "sleep", fake_sleep)

    attempts = []

    async def fetch():
        attempts.append(len(attempts) + 1)
        raise RetryableHTTP429()

    async def main():
        await guarded(fetch, rate=float("inf"))

    with pytest.raises(RetryableHTTP429):
        asyncio.run(main())

    assert len(attempts) == 3  # 1 initial attempt + MAX_RETRIES (2) retries
    assert len(delays) == 2  # one backoff sleep per retry
    # Exponential backoff with base 2.0: delays drawn from [0, 2) and [0, 4).
    assert 0.0 <= delays[0] < 2.0
    assert 0.0 <= delays[1] < 4.0


def test_non_retryable_propagates_immediately(monkeypatch):
    delays = []

    async def fake_sleep(delay):
        delays.append(delay)

    monkeypatch.setattr(ratelimit.asyncio, "sleep", fake_sleep)

    attempts = []

    async def fetch():
        attempts.append(1)
        raise BadRequestError()

    with pytest.raises(BadRequestError):
        asyncio.run(guarded(fetch))

    assert len(attempts) == 1
    assert delays == []


def test_rate_limiter_respects_max_concurrency():
    limiter = RateLimiter(requests_per_second=2.0, max_concurrency=1)
    release = asyncio.Event()
    acquired = []

    async def try_acquire():
        await limiter.acquire()
        acquired.append(1)
        await release.wait()

    async def main():
        # Prime the rate gate (2.0 rps -> 0.5s interval) so the first
        # concurrent acquire blocks in the rate slot while holding
        # its concurrency slot.
        await limiter.acquire()
        first = asyncio.create_task(try_acquire())
        await asyncio.sleep(0.05)
        second = asyncio.create_task(try_acquire())
        await asyncio.sleep(0.05)
        # The first acquire is still held, so the concurrent second
        # acquire must not have passed.
        assert len(acquired) == 0
        release.set()
        await asyncio.gather(first, second)
        return acquired

    acquired = asyncio.run(main())
    assert len(acquired) == 2
