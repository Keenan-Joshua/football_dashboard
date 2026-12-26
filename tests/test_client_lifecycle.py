"""Lifecycle tests for the FotMob client factory.

These tests must not hit the network: constructing the client and
entering its async context only creates an aiohttp session object
(no requests are made).
"""

import asyncio

from fbd.client import create_fotmob_client
from fbd.fotmob.client import Transport


def test_create_fotmob_client_context_exit():
    async def run():
        async with create_fotmob_client() as client:
            assert client is not None

    asyncio.run(run())


def test_create_fotmob_client_context_exit_no_fetch(monkeypatch):
    async def fail_fetch(self, method, **kwargs):
        raise AssertionError(f"fetch called: {method}")

    monkeypatch.setattr(Transport, "fetch", fail_fetch)

    async def run():
        async with create_fotmob_client() as client:
            assert client is not None

    asyncio.run(run())


def test_fotmob_client_close_without_enter():
    from fbd.fotmob import FotMobClient

    async def run():
        client = FotMobClient()
        assert hasattr(client, "close")
        await client.close()

    asyncio.run(run())


def test_create_fotmob_client_enters_client_context():
    async def run():
        async with create_fotmob_client() as client:
            assert client._transport._http_tier is not None
            assert client._transport._ssr_tier is not None

    asyncio.run(run())
