"""Capture the real SSR fixture payloads for the offline test suite.

Fetches the league (47), team (9825) and player (664500) overview
pages via the SSR tier and writes them to tests/fixtures/.
"""

import asyncio
import json

import aiohttp

from fbd.fotmob.ssr_tier import SsrTier

BASE = "https://www.fotmob.com"
OUT = "tests/fixtures/"


async def fetch_payloads() -> dict[str, object]:
    async with aiohttp.ClientSession() as session:
        tier = SsrTier(BASE, session)
        league = await tier.fetch("get_league", {"league_id": 47})
        team = await tier.fetch("get_team", {"team_id": 9825})
        player = await tier.fetch("get_player", {"player_id": 664500})
    return {
        "league_info.json": league,
        "team.json": team,
        "player.json": player,
    }


def write_payloads(payloads: dict[str, object]) -> None:
    for name, payload in payloads.items():
        with open(OUT + name, "w") as fh:
            json.dump(payload, fh, indent=1)


def main() -> None:
    payloads = asyncio.run(fetch_payloads())
    write_payloads(payloads)


if __name__ == "__main__":
    main()
