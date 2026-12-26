"""FotMob client factory.

Wraps :class:`fbd.fotmob.FotMobClient` in an async context manager,
wiring a :class:`fbd.ratelimit.RateLimiter` as the transport's
``rate_gate`` (per AGENTS.md, ``rate_gate=None`` is a dev-only default).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from .config import MAX_CONCURRENCY, REQUESTS_PER_SECOND
from .fotmob import FotMobClient
from .ratelimit import RateLimiter

RateGate = Callable[[], Awaitable[None]]


@asynccontextmanager
async def create_fotmob_client(
    *,
    enable_browser: bool = False,
    rate_gate: RateGate | None = None,
) -> AsyncIterator[FotMobClient]:
    """Yield a :class:`fbd.fotmob.FotMobClient`, closing it on exit.

    Args:
        enable_browser: Allow the browser tier (optional playwright dep).
        rate_gate: Async callable awaited before each tier attempt.
            Defaults to a :class:`RateLimiter` built from the configured
            budgets (``REQUESTS_PER_SECOND`` / ``MAX_CONCURRENCY``).
    """
    if rate_gate is None:
        limiter = RateLimiter(
            requests_per_second=REQUESTS_PER_SECOND,
            max_concurrency=MAX_CONCURRENCY,
        )
        rate_gate = limiter.acquire
    client = FotMobClient(rate_gate=rate_gate, enable_browser=enable_browser)
    await client.__aenter__()
    try:
        yield client
    finally:
        await client.close()


__all__ = ["create_fotmob_client"]
