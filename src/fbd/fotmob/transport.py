"""Tier orchestration and caching.

Order: HTTP (cheapest) -> SSR (page __NEXT_DATA__) -> browser (optional).
Each tier raises a typed error; transport decides whether to escalate.

`rate_gate` is an async callable awaited before every tier attempt. Wire
fbd.ratelimit's limiter into it from the client factory.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Self

import aiohttp

from .. import config
from .browser_tier import BrowserTier
from .cache import _MISS, DiskCache, MemoryCache
from .errors import (
    BlockedError,
    FetchError,
    NotFoundError,
    ParseError,
    UnsupportedEndpoint,
)
from .http_tier import HttpTier
from .ssr_tier import SsrTier

logger = logging.getLogger(__name__)

RateGate = Callable[[], Awaitable[None]]

_ESCALATE = (BlockedError, UnsupportedEndpoint, ParseError, NotFoundError)


class Transport:
    def __init__(
        self,
        *,
        base_url: str = "https://www.fotmob.com",
        api_base: str = "https://www.fotmob.com/api/data",
        raw_dir: str | Path = "data/raw/fotmob",
        enable_browser: bool = False,
        rate_gate: RateGate | None = None,
    ) -> None:
        self.base_url = base_url
        self.api_base = api_base
        self.raw = DiskCache(Path(raw_dir))
        self.mem = MemoryCache()
        self._enable_browser = enable_browser
        self._rate_gate = rate_gate
        self._session: aiohttp.ClientSession | None = None
        self._http_tier: HttpTier | None = None
        self._ssr_tier: SsrTier | None = None
        self._browser_tier: BrowserTier | None = None

    async def __aenter__(self) -> Self:
        proxy_url = os.environ.get(config.FOTMOB_PROXY_ENV)
        if proxy_url is not None and proxy_url != "":
            self._session = aiohttp.ClientSession(proxy=proxy_url)
        else:
            self._session = aiohttp.ClientSession()
        self._http_tier = HttpTier(self.api_base, self._session)
        self._ssr_tier = SsrTier(self.base_url, self._session)
        return self

    async def __aexit__(self, exc_type, exc_value, traceback) -> None:
        if self._session is not None:
            await self._session.close()
            self._session = None
        self._http_tier = None
        self._ssr_tier = None
        self._browser_tier = None

    async def fetch(self, method: str, **kwargs: Any) -> Any:
        key = (method, tuple(sorted(kwargs.items())))
        cached = self.mem.get(key)
        if cached is not _MISS:
            return cached

        tiers: list[tuple[str, Callable[[], Awaitable[Any]]]] = [
            ("http", lambda: self._http().fetch(method, kwargs)),
            ("ssr", lambda: self._ssr().fetch(method, kwargs)),
        ]
        if self._enable_browser:
            tiers.append(("browser", lambda: self._browser().fetch(method, kwargs)))

        last_exc: Exception | None = None
        for name, call in tiers:
            if self._rate_gate is not None:
                await self._rate_gate()
            try:
                payload = await call()
            except _ESCALATE as exc:
                logger.debug("tier %s could not serve %s: %s", name, method, exc)
                last_exc = exc
                continue
            except FetchError:
                raise
            self.mem.put(key, payload)
            self.raw.save(method, kwargs, payload)
            return payload

        raise last_exc or FetchError(
            f"all tiers failed for {method}", method=method,
        )

    def _http(self) -> HttpTier:
        assert self._http_tier is not None, "use Transport as an async context manager"
        return self._http_tier

    def _ssr(self) -> SsrTier:
        assert self._ssr_tier is not None, "use Transport as an async context manager"
        return self._ssr_tier

    def _browser(self) -> BrowserTier:
        if self._browser_tier is None:
            self._browser_tier = BrowserTier(self.base_url, self.api_base)
        return self._browser_tier