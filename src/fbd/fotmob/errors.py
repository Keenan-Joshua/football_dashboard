"""Exceptions raised by the FotMob client tiers.

The transport escalates tiers on BlockedError, UnsupportedEndpoint,
ParseError, and NotFoundError. Other FetchError subclasses are treated as
hard failures and bubble up.
"""

from __future__ import annotations


class FetchError(Exception):
    """Base class for any failure to fetch a FotMob payload."""

    def __init__(
        self,
        message: str,
        *,
        method: str | None = None,
        status: int | None = None,
        body: str | None = None,
    ) -> None:
        super().__init__(message)
        self.method = method
        self.status = status
        self.body = body


class BlockedError(FetchError):
    """Anti-bot rejection (401/403/429, x-mas-rejected, Turnstile)."""


class UnsupportedEndpoint(FetchError):
    """This tier cannot serve the endpoint (e.g. no SSR page exists)."""


class ParseError(FetchError):
    """Response arrived but could not be parsed into the expected shape."""


class NotFoundError(FetchError):
    """Endpoint returned 404 — wrong path or unknown id."""