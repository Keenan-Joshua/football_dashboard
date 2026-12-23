"""Tier 3: extract __NEXT_DATA__ from a web page.

FotMob is a Next.js app, so the data a page needs is embedded in the HTML
inside <script id="__NEXT_DATA__" type="application/json">. Fetching the
page and reading that script avoids the API's request signature and never
touches Turnstile, because the page is served for humans.

The extracted payload is the Next.js `props.pageProps` object. Its shape
differs per page type — fbd.normalize is responsible for pulling fields
out of it, just as it does for the API tier's JSON.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import aiohttp

from .endpoints import page_url
from .errors import (
    BlockedError,
    FetchError,
    NotFoundError,
    ParseError,
    UnsupportedEndpoint,
)

logger = logging.getLogger(__name__)

_NEXT_DATA_RE = re.compile(
    r'<script[^>]*id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
    re.DOTALL | re.IGNORECASE,
)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "en-GB,en;q=0.9",
}


class SsrTier:
    def __init__(self, base_url: str, session: aiohttp.ClientSession) -> None:
        self.base_url = base_url
        self.session = session

    async def fetch(self, method: str, kwargs: dict[str, Any]) -> Any:
        url = page_url(self.base_url, method, kwargs)
        if url is None:
            raise UnsupportedEndpoint(
                f"SSR tier has no page for {method}", method=method,
            )
        logger.debug("SSR GET %s", url)

        async with self.session.get(url, headers=DEFAULT_HEADERS) as resp:
            body = await resp.text()
            if resp.status in (401, 403, 429):
                raise BlockedError(
                    f"SSR tier blocked on {method}: {resp.status}",
                    method=method,
                    status=resp.status,
                    body=body[:200],
                )
            if resp.status == 404:
                raise NotFoundError(
                    f"SSR tier 404 on {method}",
                    method=method,
                    status=resp.status,
                    body=body[:200],
                )
            if resp.status >= 400:
                raise FetchError(
                    f"SSR tier HTTP {resp.status} on {method}",
                    method=method,
                    status=resp.status,
                    body=body[:200],
                )
            if not (200 <= resp.status < 300):
                raise FetchError(
                    f"SSR tier HTTP {resp.status} on {method}",
                    method=method,
                    status=resp.status,
                    body=body[:200],
                )
            return self._extract_next_data(method, body)

    @staticmethod
    def _extract_next_data(method: str, html: str) -> Any:
        m = _NEXT_DATA_RE.search(html)
        if not m:
            raise ParseError(
                f"__NEXT_DATA__ not found in {method} page", method=method,
            )
        try:
            data = json.loads(m.group(1))
        except json.JSONDecodeError as exc:
            raise ParseError(
                f"__NEXT_DATA__ invalid JSON on {method}: {exc}",
                method=method,
            ) from exc
        if not isinstance(data, dict):
            raise ParseError(
                f"__NEXT_DATA__ payload is not an object on {method}",
                method=method,
            )
        props = data.get("props", {})
        if not isinstance(props, dict):
            raise ParseError(
                f"__NEXT_DATA__ props is not an object on {method}",
                method=method,
            )
        pageProps = props.get("pageProps")
        if pageProps is None:
            raise ParseError(
                f"__NEXT_DATA__ missing props.pageProps on {method}",
                method=method,
            )
        return pageProps