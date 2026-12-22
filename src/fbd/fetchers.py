"""FotMob fetchers.

Each fetcher wraps one fotmob-wrapper client method call in
:func:`fbd.ratelimit.guarded`, persists the raw JSON payload to
``data/raw/fotmob/<UTC timestamp>/<method>.json``, and returns the
raw payload. Fetchers do not parse into domain models (that is task
9).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import RAW_DIR
from .ratelimit import guarded

__all__ = [
    "get_league",
    "get_league_current_season",
    "get_league_fixtures",
    "get_matches_by_date",
    "get_player",
    "get_team",
    "get_team_fixtures",
    "get_team_stats",
    "persist_raw",
    "player_stats",
    "search_player",
    "standings",
    "todays_games",
]


async def persist_raw(method: str, payload: Any) -> None:
    """Persist ``payload`` as raw JSON for ``method``.

    The file is written to ``data/raw/fotmob/<UTC timestamp>/<method>.json``.
    Directories are created as needed; an existing file for the same
    timestamp and method is overwritten.

    Args:
        method: Name of the fetcher (used as the file basename).
        payload: Raw JSON payload to write.
    """
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    raw_root = Path(RAW_DIR) / "fotmob"
    dest_dir = raw_root / stamp
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{method}.json"
    with dest.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh)


async def get_league(client: Any, league_id: int, ccode3: str = "GBR") -> Any:
    """Get league details.

    Args:
        client: FotMob client instance.
        league_id: FotMob league id.
        ccode3: Country code.

    Returns:
        The raw league payload.
    """
    raw = await guarded(lambda: client.get_league(league_id, ccode3=ccode3))
    await persist_raw("get_league", raw)
    return raw


async def get_league_current_season(client: Any, league_id: int) -> Any:
    """Get league current season.

    Args:
        client: FotMob client instance.
        league_id: FotMob league id.

    Returns:
        The raw current season payload.
    """
    raw = await guarded(lambda: client.get_league_current_season(league_id))
    await persist_raw("get_league_current_season", raw)
    return raw


async def standings(client: Any, league_id: int) -> Any:
    """Get league standings/table.

    Args:
        client: FotMob client instance.
        league_id: FotMob league id.

    Returns:
        The raw standings payload.
    """
    raw = await guarded(lambda: client.standings(league_id))
    await persist_raw("standings", raw)
    return raw


async def get_league_fixtures(client: Any, league_id: int, season: str) -> Any:
    """Get league fixtures for a season.

    Args:
        client: FotMob client instance.
        league_id: FotMob league id.
        season: Season identifier (e.g. "2025/2026").

    Returns:
        The raw fixtures payload.
    """
    raw = await guarded(lambda: client.get_league_fixtures(league_id, season))
    await persist_raw("get_league_fixtures", raw)
    return raw


async def get_team(client: Any, team_id: int, ccode3: str = "GBR") -> Any:
    """Get team details.

    Args:
        client: FotMob client instance.
        team_id: FotMob team id.
        ccode3: Country code.

    Returns:
        The raw team payload.
    """
    raw = await guarded(lambda: client.get_team(team_id, ccode3=ccode3))
    await persist_raw("get_team", raw)
    return raw


async def get_team_fixtures(client: Any, team_id: int) -> Any:
    """Get team fixtures.

    Args:
        client: FotMob client instance.
        team_id: FotMob team id.

    Returns:
        The raw team fixtures payload.
    """
    raw = await guarded(lambda: client.get_team_fixtures(team_id))
    await persist_raw("get_team_fixtures", raw)
    return raw


async def get_team_stats(
    client: Any, team_id: int, tournament_id: int, is_team_sub_tab: bool = False
) -> Any:
    """Get team statistics for a tournament.

    Args:
        client: FotMob client instance.
        team_id: FotMob team id.
        tournament_id: FotMob tournament id.
        is_team_sub_tab: Whether to include the team-sub-tab view.

    Returns:
        The raw team stats payload.
    """
    raw = await guarded(
        lambda: client.get_team_stats(team_id, tournament_id, is_team_sub_tab=is_team_sub_tab)
    )
    await persist_raw("get_team_stats", raw)
    return raw


async def search_player(client: Any, term: str, hits: int = 50) -> Any:
    """Search for players matching ``term``.

    Args:
        client: FotMob client instance.
        term: Search term.
        hits: Maximum number of suggestions.

    Returns:
        The raw search payload.
    """
    raw = await guarded(lambda: client.search_player(term, hits=hits))
    await persist_raw("search_player", raw)
    return raw


async def get_player(client: Any, player_id: int) -> Any:
    """Get player details.

    Args:
        client: FotMob client instance.
        player_id: FotMob player id.

    Returns:
        The raw player payload.
    """
    raw = await guarded(lambda: client.get_player(player_id))
    await persist_raw("get_player", raw)
    return raw


async def player_stats(
    client: Any, player_id: int, season_id: str = "0-1", is_first_season: bool = False
) -> Any:
    """Get player statistics.

    Args:
        client: FotMob client instance.
        player_id: FotMob player id.
        season_id: Season identifier (e.g. "0-1").
        is_first_season: Whether to include the first-season view.

    Returns:
        The raw player stats payload.
    """
    raw = await guarded(
        lambda: client.player_stats(player_id, season_id=season_id, is_first_season=is_first_season)
    )
    await persist_raw("player_stats", raw)
    return raw


async def todays_games(client: Any, timezone: str = "Europe/London", ccode3: str = "GBR") -> Any:
    """Get today's matches (convenience method).

    Args:
        client: FotMob client instance.
        timezone: Timezone used for the match date.
        ccode3: Country code.

    Returns:
        The raw today's games payload.
    """
    raw = await guarded(lambda: client.todays_games(timezone, ccode3=ccode3))
    await persist_raw("todays_games", raw)
    return raw


# Optional for v1 (not used by ingest yet); kept for future use.
async def get_matches_by_date(
    client: Any, date: str, timezone: str = "Europe/London", ccode3: str = "GBR"
) -> Any:
    """Get matches for a specific date.

    Args:
        client: FotMob client instance.
        date: Date identifier (e.g. "20251222").
        timezone: Timezone used for the date.
        ccode3: Country code.

    Returns:
        The raw matches payload.
    """
    raw = await guarded(lambda: client.get_matches_by_date(date, timezone, ccode3=ccode3))
    await persist_raw("get_matches_by_date", raw)
    return raw
