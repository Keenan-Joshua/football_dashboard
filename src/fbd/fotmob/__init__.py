"""Custom FotMob client (layered transport).

WARNING: FotMob's Terms of Service prohibit automated access. This package
exists for a personal, non-commercial dashboard and must be used sparingly
and respectfully. It is NOT a public API. See AGENTS.md for guardrails.

Architecture:
    client.FotMobClient   — public facade, raw endpoint methods
    transport.Transport   — tier orchestration + cache
    http_tier.HttpTier    — Tier 1: plain HTTP to /api/data/
    ssr_tier.SsrTier      — Tier 3: __NEXT_DATA__ from server-rendered pages
    browser_tier.BrowserTier — Tier 2: Playwright fallback (optional dep)

Tier order is HTTP -> SSR -> browser. A tier that raises BlockedError,
UnsupportedEndpoint, ParseError, or NotFoundError causes escalation.
"""
from .client import FotMobClient
from .errors import (
    BlockedError,
    FetchError,
    NotFoundError,
    ParseError,
    UnsupportedEndpoint,
)

__all__ = [
    "BlockedError",
    "FetchError",
    "FotMobClient",
    "NotFoundError",
    "ParseError",
    "UnsupportedEndpoint",
]