"""FotMob client factory.

Wraps the ``fotmob`` wrapper's ``FotMob`` client in an async context
manager. Proxy resolution order: explicit ``proxy_url`` argument,
then the ``FOTMOB_PROXY`` environment variable (name from
:data:`fbd.config.FOTMOB_PROXY_ENV`), then the wrapper's built-in
proxy. Token fetch stays lazy: constructing the client performs no
network I/O.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fotmob import FotMob

from .config import FOTMOB_PROXY_ENV


@asynccontextmanager
async def create_fotmob_client(proxy_url: str | None = None) -> AsyncIterator[FotMob]:
    """Yield a :class:`fotmob.FotMob` client, closing it on exit.

    Args:
        proxy_url: Explicit proxy URL. When ``None``, the
            ``FOTMOB_PROXY`` environment variable is consulted; when
            that is unset too, the wrapper's built-in proxy is used.
    """
    if proxy_url is None:
        proxy_url = os.environ.get(FOTMOB_PROXY_ENV)
    client = FotMob(proxy_url=proxy_url)
    try:
        yield client
    finally:
        await client.close()


__all__ = ["create_fotmob_client"]
