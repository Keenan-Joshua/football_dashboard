"""Public FotMob client facade.

Raw endpoint methods that hide the tier machinery from fbd.fetchers. Each
method returns the raw payload (dict or list) for one endpoint. Slicing
payloads into domain models (standings rows, fixture lists, season string)
is the job of fbd.normalize, not this class.

ToS reminder: this client hits FotMob's undocumented endpoints. Use it
sparingly, cache aggressively, and do not redistribute its output.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Self
from zoneinfo import ZoneInfo

from .transport import RateGate, Transport


def _extract_current_season(raw: Any) -> str:
    """Tolerantly pull the current season string out of a league payload."""
    if isinstance(raw, dict):
        for key in ("season", "currentSeason", "current_season", "selectedSeason"):
            if key in raw:
                return str(raw[key])
        for value in raw.values():
            season = _extract_current_season(value)
            if season:
                return season
    return ""


def _extract_fixtures(raw: Any) -> list[Any]:
    """Tolerantly pull a fixture list out of a team payload."""
    if isinstance(raw, dict):
        for key in ("fixtures", "allFixtures", "matchFixtures", "items", "results"):
            value = raw.get(key)
            if isinstance(value, list):
                return value
        for value in raw.values():
            fixtures = _extract_fixtures(value)
            if fixtures:
                return fixtures
    elif isinstance(raw, list):
        return raw
    return []


class FotMobClient:
    def __init__(
        self,
        *,
        base_url: str = "https://www.fotmob.com",
        api_base: str = "https://www.fotmob.com/api/data",
        raw_dir: str = "data/raw/fotmob",
        enable_browser: bool = False,
        rate_gate: RateGate | None = None,
    ) -> None:
        self._transport = Transport(
            base_url=base_url,
            api_base=api_base,
            raw_dir=raw_dir,
            enable_browser=enable_browser,
            rate_gate=rate_gate,
        )

    async def __aenter__(self) -> Self:
        await self._transport.__aenter__()
        return self

    async def __aexit__(self, exc_type, exc_value, traceback) -> None:
        await self._transport.__aexit__(exc_type, exc_value, traceback)

    # --- raw endpoint methods ------------------------------------------

    async def get_league(
        self, league_id: int, *, ccode3: str | None = None,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {"league_id": league_id}
        if ccode3:
            kwargs["ccode3"] = ccode3
        return await self._transport.fetch("get_league", **kwargs)

    async def get_team(
        self, team_id: int, *, ccode3: str | None = None,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {"team_id": team_id}
        if ccode3:
            kwargs["ccode3"] = ccode3
        return await self._transport.fetch("get_team", **kwargs)

    async def get_player(self, player_id: int) -> dict[str, Any]:
        return await self._transport.fetch("get_player", player_id=player_id)

    async def get_match(self, match_id: int) -> dict[str, Any]:
        return await self._transport.fetch("get_match", match_id=match_id)

    async def get_matches_by_date(
        self, date: str, timezone: str = "Europe/London", ccode3: str = "GBR",
    ) -> Any:
        """`date` is YYYYMMDD."""
        return await self._transport.fetch(
            "get_matches_by_date",
            date=date,
            timezone=timezone,
            ccode3=ccode3,
        )

    async def search(
        self, term: str, *, lang: str = "en", hits: int = 50,
    ) -> Any:
        return await self._transport.fetch(
            "search", term=term, lang=lang, hits=hits,
        )

    async def standings(self, league_id: int) -> Any:
        return await self._transport.fetch("standings", league_id=league_id)

    async def get_league_fixtures(self, league_id: int, season: str) -> Any:
        return await self._transport.fetch(
            "get_league_fixtures", league_id=league_id, season=season,
        )

    async def get_team_stats(
        self, team_id: int, tournament_id: int, is_team_sub_tab: bool = False,
    ) -> Any:
        return await self._transport.fetch(
            "get_team_stats",
            team_id=team_id,
            tournament_id=tournament_id,
            is_team_sub_tab=is_team_sub_tab,
        )

    async def player_stats(
        self, player_id: int, season_id: str = "0-1", is_first_season: bool = False,
    ) -> Any:
        return await self._transport.fetch(
            "player_stats",
            player_id=player_id,
            season_id=season_id,
            is_first_season=is_first_season,
        )

    async def search_player(self, term: str, hits: int = 50) -> list:
        result = await self.search(term, hits=hits)
        if not isinstance(result, list):
            return []
        return [
            item for item in result if isinstance(item, dict) and item.get("type") == "player"
        ]

    async def get_league_current_season(self, league_id: int) -> str:
        raw = await self.get_league(league_id)
        return _extract_current_season(raw)

    async def get_team_fixtures(self, team_id: int) -> list:
        raw = await self.get_team(team_id)
        return _extract_fixtures(raw)

    # --- convenience wrappers ------------------------------------------

    async def todays_games(self, timezone: str = "Europe/London", ccode3: str = "GBR") -> Any:
        now = datetime.now(ZoneInfo(timezone))
        today = now.strftime("%Y%m%d")
        return await self.get_matches_by_date(today, timezone=timezone, ccode3=ccode3)
