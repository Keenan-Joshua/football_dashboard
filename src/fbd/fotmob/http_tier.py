"""Tier 1: plain HTTP against FotMob's JSON API.

Cheapest and fastest path. Works for endpoints that do not require the
x-mas request signature. When FotMob answers 401/403/429 the tier raises
BlockedError so the transport can escalate.

Headers mimic a normal desktop Chrome session. Do not add spoofing beyond
this — the point is to look like a browser, not to hide.
"""

from __future__ import annotations

import logging
from typing import Any

import aiohttp

from .endpoints import ENDPOINTS, api_url
from .errors import BlockedError, FetchError, NotFoundError, ParseError

logger = logging.getLogger(__name__)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-GB,en;q=0.9",
    "Referer": "https://www.fotmob.com/",
    "Origin": "https://www.fotmob.com",
}


class HttpTier:
    def __init__(self, api_base: str, session: aiohttp.ClientSession) -> None:
        self.api_base = api_base
        self.session = session

    async def fetch(self, method: str, kwargs: dict[str, Any]) -> Any:
        ep = ENDPOINTS[method]
        params = ep.build_params(kwargs)
        url = api_url(self.api_base, method, params)
        logger.debug("HTTP GET %s", url)

        async with self.session.get(url, headers=DEFAULT_HEADERS) as resp:
            body = await resp.text()
            if resp.status in (401, 403, 429):
                raise BlockedError(
                    f"HTTP tier blocked on {method}: {resp.status}",
                    method=method,
                    status=resp.status,
                    body=body[:200],
                )
            if resp.status == 404:
                raise NotFoundError(
                    f"HTTP tier 404 on {method}",
                    method=method,
                    status=404,
                    body=body[:200],
                )
            if resp.status >= 400:
                raise FetchError(
                    f"HTTP tier error on {method}: {resp.status}",
                    method=method,
                    status=resp.status,
                    body=body[:200],
                )
            try:
                return await resp.json(content_type=None)
            except Exception as exc:
                # 200 with non-JSON usually means an HTML challenge page.
                raise ParseError(
                    f"HTTP tier invalid JSON on {method}: {exc}",
                    method=method,
                    status=resp.status,
                    body=body[:200],
                ) from exc