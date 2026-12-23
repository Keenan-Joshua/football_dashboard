"""Tier 2: headless browser fallback (optional dependency).

Used when the HTTP tier is blocked (x-mas signature / Turnstile) and the
SSR tier has no page for the endpoint. The browser loads a FotMob page,
lets it solve Turnstile, and captures the JSON API response the page
itself makes.

Only imported when the `fbd[browser]` extra is installed. Import is lazy
so the base install has no browser deps.

Requires:
    pip install 'fbd[browser]'
    playwright install chromium

An alternative implementation using nodriver exists in the wild; swap the
body of `fetch` if you prefer that driver.
"""

from __future__ import annotations

import logging
from typing import Any

from .endpoints import ENDPOINTS, api_url, page_url
from .errors import BlockedError, FetchError, UnsupportedEndpoint

logger = logging.getLogger(__name__)

_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


class BrowserTier:
    def __init__(
        self,
        base_url: str,
        api_base: str = "https://www.fotmob.com/api/data",
    ) -> None:
        self.base_url = base_url
        self.api_base = api_base

    async def fetch(self, method: str, kwargs: dict[str, Any]) -> Any:
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise FetchError(
                "browser tier requires playwright; install fbd[browser]",
                method=method,
            ) from exc

        if method not in ENDPOINTS:
            raise UnsupportedEndpoint(f"unknown endpoint: {method}", method=method)
        ep = ENDPOINTS[method]
        params = ep.build_params(kwargs)
        target_api = api_url(self.api_base, method, params)
        landing = page_url(self.base_url, method, kwargs) or f"{self.base_url}/"

        async with async_playwright() as p:
            browser: Any = None
            try:
                browser = await p.chromium.launch(headless=True)
                ctx = await browser.new_context(user_agent=_USER_AGENT)
                page = await ctx.new_page()
                try:
                    async with page.expect_response(
                        lambda r: r.url.split("?")[0] == target_api.split("?")[0],
                        timeout=20_000,
                    ) as info:
                        await page.goto(landing, wait_until="domcontentloaded")
                    response = await info.value
                    return await response.json()
                except Exception as exc:
                    raise BlockedError(
                        f"browser tier could not capture {method}: {exc}",
                        method=method,
                    ) from exc
            finally:
                if browser is not None:
                    await browser.close()
