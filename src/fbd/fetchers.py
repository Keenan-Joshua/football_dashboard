"""FotMob fetchers.

Thin wrappers over the raw endpoint methods on :class:`FotMobClient`.
Each fetcher awaits a raw payload from the client, hands the payload to
a :func:`fbd.normalize.parse_*` function where one exists, and returns
the parsed domain object(s). Fetchers without a parser
(``get_league``, ``get_team``, ``get_player``, ``search_player``)
return the raw payload.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from . import normalize
from .models import Match, PlayerStat, Standing, TeamStat

if TYPE_CHECKING:
    from .fotmob.client import FotMobClient

__all__ = [
    "get_league",
    "get_league_current_season",
    "get_league_fixtures",
    "get_matches_by_date",
    "get_player",
    "get_team",
    "get_team_fixtures",
    "get_team_stats",
    "player_stats",
    "search_player",
    "standings",
    "todays_games",
]


async def get_league(
    client: FotMobClient, league_id: int, ccode3: str | None = None
) -> dict:
    """Get league details.

    Args:
        client: FotMob client instance.
        league_id: FotMob league id.
        ccode3: Country code.

    Returns:
        The raw league payload.
    """
    raw = await client.get_league(league_id, ccode3=ccode3)
    return raw


async def get_league_current_season(client: FotMobClient, league_id: int) -> str:
    """Get league current season.

    Args:
        client: FotMob client instance.
        league_id: FotMob league id.

    Returns:
        The current season string.
    """
    raw = await client.get_league_current_season(league_id)
    return normalize.parse_current_season(raw)


async def standings(client: FotMobClient, league_id: int) -> list[Standing]:
    """Get league standings/table.

    Derived from the league payload (the ``/data/tltable`` API endpoint
    is not exposed by the client; the league page's ``table`` field is).

    Args:
        client: FotMob client instance.
        league_id: FotMob league id.

    Returns:
        The parsed standings rows.
    """
    raw = await client.get_league(league_id)
    return normalize.parse_standings(raw)


async def get_league_fixtures(
    client: FotMobClient, league_id: int, season: str
) -> list[Match]:
    """Get league fixtures for a season.

    Derived from the league payload (the ``/data/fixtures`` API endpoint
    is not exposed by the client; the league page's ``fixtures`` field
    is). ``season`` is accepted for signature compatibility but the
    payload is taken from ``get_league``.

    Args:
        client: FotMob client instance.
        league_id: FotMob league id.
        season: Season identifier (e.g. "2025/2026").

    Returns:
        The parsed match objects.
    """
    raw = await client.get_league(league_id)
    return normalize.parse_fixtures(raw)


async def get_team(
    client: FotMobClient, team_id: int, ccode3: str | None = None
) -> dict:
    """Get team details.

    Args:
        client: FotMob client instance.
        team_id: FotMob team id.
        ccode3: Country code.

    Returns:
        The raw team payload.
    """
    raw = await client.get_team(team_id, ccode3=ccode3)
    return raw


async def get_team_fixtures(client: FotMobClient, team_id: int) -> list[Match]:
    """Get team fixtures.

    Args:
        client: FotMob client instance.
        team_id: FotMob team id.

    Returns:
        The parsed match objects.
    """
    raw = await client.get_team_fixtures(team_id)
    return normalize.parse_team_fixtures(raw)


async def get_team_stats(
    client: FotMobClient,
    team_id: int,
    tournament_id: int,
    is_team_sub_tab: bool = False,
) -> list[TeamStat]:
    """Get team statistics for a tournament.

    Args:
        client: FotMob client instance.
        team_id: FotMob team id.
        tournament_id: FotMob tournament id.
        is_team_sub_tab: Whether to include the team-sub-tab view.

    Returns:
        The parsed team stat objects.
    """
    raw = await client.get_team_stats(
        team_id, tournament_id, is_team_sub_tab=is_team_sub_tab
    )
    return normalize.parse_team_stats(raw)


async def search_player(client: FotMobClient, term: str, hits: int = 50) -> list:
    """Search for players matching ``term``.

    Args:
        client: FotMob client instance.
        term: Search term.
        hits: Maximum number of suggestions.

    Returns:
        The raw list of player suggestions.
    """
    raw = await client.search_player(term, hits=hits)
    return raw


async def get_player(client: FotMobClient, player_id: int) -> dict:
    """Get player details.

    Args:
        client: FotMob client instance.
        player_id: FotMob player id.

    Returns:
        The raw player payload.
    """
    raw = await client.get_player(player_id)
    return raw


async def player_stats(
    client: FotMobClient,
    player_id: int,
    season_id: str = "0-1",
    is_first_season: bool = False,
) -> list[PlayerStat]:
    """Get player statistics.

    Args:
        client: FotMob client instance.
        player_id: FotMob player id.
        season_id: Season identifier (e.g. "0-1"). Note: no single
            endpoint yields this for arbitrary players; ingest must
            supply it (e.g. by extracting it from the league payload
            via parse_current_season, or from a player/league page).
        is_first_season: Whether to include the first-season view.

    Returns:
        The parsed player stat objects.
    """
    raw = await client.player_stats(
        player_id, season_id=season_id, is_first_season=is_first_season
    )
    return normalize.parse_player_stats(raw)


async def todays_games(client: FotMobClient) -> Any:
    """Get today's matches (convenience method).

    Args:
        client: FotMob client instance.

    Returns:
        The raw today's games payload.
    """
    raw = await client.todays_games()
    return raw


async def get_matches_by_date(client: FotMobClient, date: str) -> Any:
    """Get matches for a specific date.

    Args:
        client: FotMob client instance.
        date: Date identifier (e.g. "20251222").

    Returns:
        The raw matches payload.
    """
    raw = await client.get_matches_by_date(date)
    return raw
