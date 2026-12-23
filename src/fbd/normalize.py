"""Tolerant raw FotMob JSON -> domain model parsing.

Every ``parse_*`` function accepts the raw payload of one endpoint
(a dict, a list, or anything else) and never raises on unexpected
shapes: non-dict/list payloads yield empty results, malformed items
are skipped, and missing optional fields fall back to defaults.
"""

from __future__ import annotations

from typing import Any

from .models import Match, MatchStatus, PlayerStat, Standing, TeamStat

__all__ = [
    "parse_current_season",
    "parse_fixtures",
    "parse_player_stats",
    "parse_search_player",
    "parse_standings",
    "parse_team_fixtures",
    "parse_team_stats",
]

_STANDING_REQUIRED = ("league_id", "season", "team_id", "position")
_MATCH_REQUIRED = ("id", "league_id", "season", "home_team_id", "away_team_id")


def _to_int(value: Any) -> int | None:
    """Coerce ``value`` to ``int``; return ``None`` when impossible."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    if isinstance(value, str):
        text = value.strip()
        try:
            return int(text)
        except ValueError:
            try:
                return int(float(text))
            except ValueError:
                return None
    return None


def _first_present(mapping: dict[str, Any], *keys: str) -> Any:
    """Return the first key in ``keys`` that exists with a non-None value."""
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return None


def _first_str(mapping: dict[str, Any], *keys: str) -> str | None:
    """Return the first key in ``keys`` whose value is a string."""
    value = _first_present(mapping, *keys)
    if isinstance(value, str):
        return value
    return None


def _items(raw: Any) -> list[Any]:
    """Extract the list of payload items from ``raw``.

    ``raw`` may already be a list, a dict with a list-valued key
    (``data``, ``items``, ``matches``, ``results``, ``elements``),
    or a dict wrapping a list under one of those keys.
    """
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        for key in ("data", "items", "matches", "results", "elements"):
            value = raw.get(key)
            if isinstance(value, list):
                return value
        for key in ("data", "items", "matches", "results"):
            value = raw.get(key)
            if isinstance(value, dict):
                inner = value.get("data")
                if isinstance(inner, list):
                    return inner
    return []


def _parse_status(value: Any) -> MatchStatus:
    """Coerce a raw status value into a :class:`MatchStatus`."""
    if isinstance(value, MatchStatus):
        return value
    if isinstance(value, str):
        text = value.strip().lower()
        for member in MatchStatus:
            if text in (member.value, member.name.lower()):
                return member
        return MatchStatus.SCHEDULED
    if isinstance(value, dict):
        if value.get("finished") is True:
            return MatchStatus.FINISHED
        if value.get("started") is True:
            return MatchStatus.LIVE
    return MatchStatus.SCHEDULED


def _parse_match(item: Any) -> Match | None:
    """Map one raw match item to a :class:`Match`, or ``None``."""
    if not isinstance(item, dict):
        return None
    if any((key not in item or item[key] is None) for key in _MATCH_REQUIRED):
        return None
    match_id = _to_int(item.get("id"))
    league_id = _to_int(item.get("league_id"))
    home_team_id = _to_int(item.get("home_team_id"))
    away_team_id = _to_int(item.get("away_team_id"))
    season = item.get("season")
    if (
        match_id is None
        or league_id is None
        or home_team_id is None
        or away_team_id is None
        or not isinstance(season, str)
    ):
        return None
    return Match(
        id=match_id,
        league_id=league_id,
        season=season,
        home_team_id=home_team_id,
        away_team_id=away_team_id,
        kickoff=_first_str(item, "kickoff", "utcTime", "startTime"),
        status=_parse_status(_first_present(item, "status")),
        home_score=_to_int(_first_present(item, "homeScore", "home_score")),
        away_score=_to_int(_first_present(item, "awayScore", "away_score")),
        competition=_first_str(item, "competition", "competitionName"),
        round=_to_int(_first_present(item, "round", "roundNumber", "round_id")),
    )


def _parse_matches(raw: Any) -> list[Match]:
    """Parse a raw fixture payload into a list of :class:`Match`."""
    matches: list[Match] = []
    for item in _items(raw):
        match = _parse_match(item)
        if match is not None:
            matches.append(match)
    return matches


def parse_standings(raw: Any) -> list[Standing]:
    """Parse a raw standings payload into a list of :class:`Standing`.

    The payload may be a list of items or a dict with a ``data`` list.
    Items missing any required key (``league_id``, ``season``,
    ``team_id``, ``position``) are skipped.
    """
    standings: list[Standing] = []
    for item in _items(raw):
        if not isinstance(item, dict):
            continue
        if any((key not in item or item[key] is None) for key in _STANDING_REQUIRED):
            continue
        league_id = _to_int(item.get("league_id"))
        team_id = _to_int(item.get("team_id"))
        position = _to_int(item.get("position"))
        season = item.get("season")
        if (
            league_id is None
            or team_id is None
            or position is None
            or not isinstance(season, str)
        ):
            continue
        form = item.get("form")
        if not isinstance(form, list):
            form = None
        standings.append(
            Standing(
                league_id=league_id,
                season=season,
                team_id=team_id,
                position=position,
                played=_to_int(item.get("played")),
                won=_to_int(item.get("won")),
                drawn=_to_int(item.get("drawn")),
                lost=_to_int(item.get("lost")),
                gf=_to_int(item.get("gf")),
                ga=_to_int(item.get("ga")),
                gd=_to_int(item.get("gd")),
                points=_to_int(item.get("points")),
                form=form,
            )
        )
    return standings


def parse_fixtures(raw: Any) -> list[Match]:
    """Parse a raw league/team fixture payload into a list of :class:`Match`."""
    return _parse_matches(raw)


def parse_team_fixtures(raw: Any) -> list[Match]:
    """Parse a raw team fixture payload into a list of :class:`Match`."""
    return _parse_matches(raw)


def _find_season(obj: Any) -> Any:
    """Search ``obj`` (nested dicts/lists) for a season string."""
    if isinstance(obj, dict):
        for key in ("selectedSeason", "season"):
            if key in obj:
                value = obj[key]
                if isinstance(value, str) and value:
                    return value
        for value in obj.values():
            found = _find_season(value)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = _find_season(value)
            if found is not None:
                return found
    return None


def parse_current_season(raw: Any) -> str:
    """Extract a season string from a raw current-season payload."""
    if isinstance(raw, str):
        return raw
    found = _find_season(raw)
    return found if isinstance(found, str) else ""


def _stat_id(item: dict[str, Any], *keys: str) -> int | None:
    value = _first_present(item, *keys)
    if value is None:
        return None
    return _to_int(value)


def _season_of(item: dict[str, Any]) -> str | None:
    value = item.get("season")
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return str(value)


def parse_team_stats(raw: Any) -> list[TeamStat]:
    """Parse a raw team stats payload into a list of :class:`TeamStat`."""
    stats: list[TeamStat] = []
    for item in _items(raw):
        if not isinstance(item, dict):
            continue
        team_id = _stat_id(item, "team_id", "teamId", "id")
        if team_id is None:
            continue
        stats.append(
            TeamStat(
                team_id=team_id,
                league_id=_stat_id(item, "league_id", "leagueId"),
                season=_season_of(item),
                raw=item,
            )
        )
    return stats


def parse_player_stats(raw: Any) -> list[PlayerStat]:
    """Parse a raw player stats payload into a list of :class:`PlayerStat`."""
    stats: list[PlayerStat] = []
    for item in _items(raw):
        if not isinstance(item, dict):
            continue
        player_id = _stat_id(item, "player_id", "playerId", "id")
        if player_id is None:
            continue
        stats.append(
            PlayerStat(
                player_id=player_id,
                league_id=_stat_id(item, "league_id", "leagueId"),
                season=_season_of(item),
                raw=item,
            )
        )
    return stats


def parse_search_player(raw: Any) -> list:
    """Return the list of player-type suggestions from ``raw``.

    If ``raw`` is not a list, an empty list is returned.
    """
    if not isinstance(raw, list):
        return []
    suggestions: list[Any] = []
    for item in raw:
        if isinstance(item, dict) and item.get("type") not in (None, "player"):
            continue
        suggestions.append(item)
    return suggestions
