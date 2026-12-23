"""FotMob endpoint registry.

Every endpoint has:
  api_path       path under https://www.fotmob.com/api/data/ (HTTP tier)
  page_path      web-page path whose __NEXT_DATA__ carries the same data
                 (SSR tier), or None if no SSR form is known
  build_params   maps client kwargs to query params

FotMob has changed the API prefix (old /api/ -> new /api/data/) and may
change paths again. Keep all path knowledge here so updates are one file.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode


@dataclass(frozen=True)
class Endpoint:
    api_path: str
    page_path: str | None
    build_params: Callable[[dict[str, Any]], dict[str, Any]]


def _league_params(kwargs: dict[str, Any]) -> dict[str, Any]:
    p = {"id": kwargs["league_id"]}
    if kwargs.get("ccode3"):
        p["ccode3"] = kwargs["ccode3"]
    return p


def _team_params(kwargs: dict[str, Any]) -> dict[str, Any]:
    return {"id": kwargs["team_id"]}


def _player_params(kwargs: dict[str, Any]) -> dict[str, Any]:
    return {"id": kwargs["player_id"]}


def _match_params(kwargs: dict[str, Any]) -> dict[str, Any]:
    return {"matchId": kwargs["match_id"]}


def _standings_params(kwargs: dict[str, Any]) -> dict[str, Any]:
    return {"league_id": kwargs["league_id"]}


def _league_fixtures_params(kwargs: dict[str, Any]) -> dict[str, Any]:
    return {"id": kwargs["league_id"], "season": kwargs["season"]}


def _team_stats_params(kwargs: dict[str, Any]) -> dict[str, Any]:
    return {
        "teamId": kwargs["team_id"],
        "tournamentId": kwargs["tournament_id"],
        "isTeamSubTab": str(kwargs["is_team_sub_tab"]).lower(),
    }


def _player_stats_params(kwargs: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": kwargs["player_id"],
        "seasonId": kwargs["season_id"],
        "isFirstSeason": str(kwargs["is_first_season"]).lower(),
    }


def _date_params(kwargs: dict[str, Any]) -> dict[str, Any]:
    p: dict[str, Any] = {"date": kwargs["date"]}
    p["timezone"] = kwargs.get("timezone", "Europe/London")
    p["ccode3"] = kwargs.get("ccode3", "GBR")
    return p


def _search_params(kwargs: dict[str, Any]) -> dict[str, Any]:
    p = {"term": kwargs["term"], "lang": kwargs.get("lang", "en")}
    if "hits" in kwargs:
        p["hits"] = kwargs["hits"]
    return p


ENDPOINTS: dict[str, Endpoint] = {
    "get_league": Endpoint(
        api_path="/leagues",
        page_path="/leagues/{league_id}/overview",
        build_params=_league_params,
    ),
    "get_team": Endpoint(
        api_path="/teams",
        page_path="/teams/{team_id}/overview",
        build_params=_team_params,
    ),
    "get_player": Endpoint(
        api_path="/playerData",
        page_path="/players/{player_id}/overview",
        build_params=_player_params,
    ),
    "get_match": Endpoint(
        api_path="/matchDetails",
        page_path="/match/{match_id}",
        build_params=_match_params,
    ),
    "get_matches_by_date": Endpoint(
        api_path="/matches",
        page_path="/matches/{date}",
        build_params=_date_params,
    ),
    "search": Endpoint(
        api_path="/search/suggest",
        page_path=None,  # search is not SSR-friendly
        build_params=_search_params,
    ),
    "standings": Endpoint(
        api_path="/tltable",
        page_path=None,
        build_params=_standings_params,
    ),
    "get_league_fixtures": Endpoint(
        api_path="/fixtures",
        page_path=None,
        build_params=_league_fixtures_params,
    ),
    "get_team_stats": Endpoint(
        api_path="/teamseasonstats",
        page_path=None,
        build_params=_team_stats_params,
    ),
    "player_stats": Endpoint(
        api_path="/playerStats",
        page_path=None,
        build_params=_player_stats_params,
    ),
}


def api_url(base: str, method: str, params: dict[str, Any]) -> str:
    """Build the full JSON-API URL for the HTTP tier."""
    ep = ENDPOINTS[method]
    qs = urlencode(params)
    return f"{base.rstrip('/')}{ep.api_path}" + (f"?{qs}" if qs else "")


def page_url(base: str, method: str, kwargs: dict[str, Any]) -> str | None:
    """Build the SSR page URL, or None if the endpoint has no SSR form."""
    ep = ENDPOINTS[method]
    if ep.page_path is None:
        return None
    try:
        path = ep.page_path.format(**kwargs)
    except KeyError:
        return None
    return f"{base.rstrip('/')}{path}"
