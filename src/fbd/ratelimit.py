"""Rate limiter + retry/backoff wrapper for FotMob API calls.

All fetchers should route their request through :func:`guarded` so
that concurrency (``MAX_CONCURRENCY``), the request rate
(``REQUESTS_PER_SECOND``), and retry/backoff behavior are applied in
one place. Non-retryable failures (other 4xx statuses, connection
errors, ...) propagate immediately without retry.
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Callable
from typing import Any

from .config import (
    BACKOFF_BASE_SECONDS,
    MAX_CONCURRENCY,
    MAX_RETRIES,
    REQUESTS_PER_SECOND,
)

# Module-level semaphore; also the default for ``guarded``.
sem = asyncio.Semaphore(MAX_CONCURRENCY)

# Monotonic timestamp (seconds) after which the next request may start.
_next_allowed = 0.0

# HTTP status codes that are worth retrying.
RETRYABLE_STATUSES = frozenset({403, 429, 500, 502, 503, 504})

# Upper bound for a single backoff delay (seconds).
BACKOFF_CAP_SECONDS = 30.0

# A fetch callable takes no arguments and returns an awaitable payload.
FetchFn = Callable[[], Any]


def is_retryable(exc: BaseException) -> bool:
    """Return True when ``exc`` carries a retryable HTTP status.

    The status is read from the exception's ``status`` attribute
    (``getattr(exc, "status", None)``); exceptions without a
    ``status`` attribute (e.g. connection errors) are not retryable.
    """
    status = getattr(exc, "status", None)
    return status in RETRYABLE_STATUSES


async def _await_rate_slot(rate: float) -> None:
    """Block until a new request may start.

    At most ``rate`` requests/second may start: sleep until
    ``_next_allowed`` is reached (if needed), then advance the
    pacing timestamp by ``1/rate`` seconds. Waiters re-check after
    each sleep so that only one request gets each rate slot.
    """
    global _next_allowed
    while True:
        now = time.monotonic()
        delay = _next_allowed - now
        if delay <= 0:
            break
        await asyncio.sleep(delay)
    _next_allowed = time.monotonic() + 1.0 / rate


async def _run_attempt(fetch_fn: FetchFn, sem: asyncio.Semaphore, rate: float) -> Any:
    """Run a single attempt: take a concurrency slot, pace, then fetch."""
    await sem.acquire()
    try:
        await _await_rate_slot(rate)
        return await fetch_fn()
    finally:
        sem.release()


class RateLimiter:
    """Concurrency + pacing gate for request starts.

    Owns a semaphore (``max_concurrency``) and reuses the module-level
    pacing machinery (:func:`_await_rate_slot`) so at most
    ``requests_per_second`` request starts occur per second.

    Usable as ``rate_gate=limiter.acquire``: the Transport awaits
    ``acquire()`` before each tier attempt.
    """

    def __init__(self, requests_per_second: float = 1.0, max_concurrency: int = 2) -> None:
        self._sem = asyncio.Semaphore(max_concurrency)
        self._rate = requests_per_second

    async def acquire(self) -> None:
        """Block until this request may start.

        Concurrency: at most ``max_concurrency`` acquires may be in
        flight at once (the semaphore is held while waiting for a
        rate slot). Rate: at most ``requests_per_second`` acquires
        may pass per second (the pacing machinery is shared with
        :func:`guarded`).
        """
        await self._sem.acquire()
        try:
            await _await_rate_slot(self._rate)
        finally:
            self._sem.release()


async def guarded(
    fetch_fn: FetchFn,
    *,
    sem: asyncio.Semaphore | None = None,
    rate: float | None = None,
) -> Any:
    """Run ``fetch_fn`` under the concurrency semaphore and request rate.

    Concurrency: ``sem`` (default: the module-level semaphore) is
    acquired before each attempt. Rate: at most ``rate``
    (default: ``REQUESTS_PER_SECOND``) requests/second start. Retry:
    retryable failures (see :func:`is_retryable`) are retried up to
    ``MAX_RETRIES`` additional attempts with exponential backoff
    plus jitter; everything else propagates immediately.

    Args:
        fetch_fn: Async callable (no args) performing one API request.
        sem: Semaphore limiting concurrent attempts.
        rate: Maximum number of request starts per second.

    Returns:
        Whatever ``fetch_fn`` returns on success.
    """
    if sem is None:
        # Resolve the default to the module-level semaphore.
        sem = globals()["sem"]
    if rate is None:
        rate = REQUESTS_PER_SECOND
    attempt = 0
    while True:
        try:
            return await _run_attempt(fetch_fn, sem, rate)
        except Exception as exc:
            if not is_retryable(exc) or attempt >= MAX_RETRIES:
                raise
            # Exponential backoff with jitter: delays 2s, 4s, 8s, ...
            # for the first MAX_RETRIES retries, capped at
            # BACKOFF_CAP_SECONDS.
            cap = min(BACKOFF_CAP_SECONDS, BACKOFF_BASE_SECONDS ** (attempt + 1))
            delay = random.uniform(0, cap)
            await asyncio.sleep(delay)
            attempt += 1


__all__ = ["RETRYABLE_STATUSES", "RateLimiter", "guarded", "is_retryable", "sem"]
