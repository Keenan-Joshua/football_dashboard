"""Tolerant raw FotMob JSON -> domain model parsing.

Every ``parse_*`` function accepts the raw payload of one endpoint
(a dict, a list, or anything else) and never raises on unexpected
shapes: non-dict/list payloads yield empty results, malformed items
are skipped, and missing optional fields fall back to defaults.
"""

from __future__ import annotations

from typing import Any

from .models import (
    League,
    Match,
    MatchStatus,
    Player,
    PlayerStat,
    Standing,
    Team,
    TeamStat,
)

__all__ = [
    "parse_current_season",
    "parse_fixtures",
    "parse_league",
    "parse_player",
    "parse_player_stats",
    "parse_search_player",
    "parse_standings",
    "parse_team",
    "parse_team_fixtures",
    "parse_team_stats",
]

_STANDING_REQUIRED = ("league_id", "season", "team_id", "position")
_MATCH_REQUIRED = ("id", "league_id", "season")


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
    if home_team_id is None:
        home = item.get("home")
        if isinstance(home, dict):
            home_team_id = _to_int(home.get("id"))
    away_team_id = _to_int(item.get("away_team_id"))
    if away_team_id is None:
        away = item.get("away")
        if isinstance(away, dict):
            away_team_id = _to_int(away.get("id"))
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


def _ssr_context(raw: Any) -> tuple[int, str] | None:
    """Extract (league_id, season) from an SSR league payload's details."""
    if not isinstance(raw, dict):
        return None
    league_id: int | None = None
    season: str | None = None
    details = raw.get("details")
    if isinstance(details, dict):
        league_id = _to_int(details.get("id"))
        candidate = details.get("selectedSeason")
        if isinstance(candidate, str):
            season = candidate
    if (league_id is None or season is None) and isinstance(raw.get("table"), list):
        entry = raw["table"][0] if raw["table"] else None
        if isinstance(entry, dict):
            data = entry.get("data")
            if isinstance(data, dict):
                if league_id is None:
                    league_id = _to_int(data.get("leagueId"))
                candidate = data.get("selectedSeason")
                if season is None and isinstance(candidate, str):
                    season = candidate
    if league_id is None or season is None:
        return None
    return league_id, season


def _ssr_standings_rows(raw: Any) -> list[dict[str, Any]] | None:
    """Extract standings rows from the SSR league payload shape."""
    if not isinstance(raw, dict):
        return None
    table = raw.get("table")
    if not isinstance(table, list) or not table or not isinstance(table[0], dict):
        return None
    data = table[0].get("data")
    if not isinstance(data, dict):
        return None
    table_data = data.get("table")
    if not isinstance(table_data, dict):
        return None
    rows = table_data.get("all")
    if not isinstance(rows, list):
        return None
    return [row for row in rows if isinstance(row, dict)]


def _ssr_row_to_standing(item: dict[str, Any], league_id: int, season: str) -> Standing:
    """Map one SSR standings row to a :class:`Standing`."""
    return Standing(
        league_id=league_id,
        season=season,
        team_id=_to_int(item.get("id")),
        position=_to_int(item.get("idx")),
        played=_to_int(item.get("played")),
        won=_to_int(item.get("wins")),
        drawn=_to_int(item.get("draws")),
        lost=_to_int(item.get("losses")),
        points=_to_int(item.get("pts")),
    )


def _ssr_fixture_items(raw: Any) -> list[dict[str, Any]] | None:
    """Extract match items from the SSR league payload shape."""
    if not isinstance(raw, dict):
        return None
    fixtures = raw.get("fixtures")
    if not isinstance(fixtures, dict):
        return None
    items = fixtures.get("allMatches")
    if not isinstance(items, list):
        return None
    return [item for item in items if isinstance(item, dict)]


def _ssr_match_to_match(item: dict[str, Any], league_id: int, season: str) -> Match | None:
    """Map one SSR date-feed match item to a :class:`Match`."""
    match_id = _to_int(item.get("id"))
    home = item.get("home")
    away = item.get("away")
    home_team_id = _to_int(home.get("id")) if isinstance(home, dict) else None
    away_team_id = _to_int(away.get("id")) if isinstance(away, dict) else None
    if match_id is None or home_team_id is None or away_team_id is None:
        return None
    status = item.get("status")
    kickoff = None
    status_value = MatchStatus.SCHEDULED
    home_score = None
    away_score = None
    if isinstance(status, dict):
        kickoff = _first_str(status, "utcTime")
        if status.get("finished") is True:
            status_value = MatchStatus.FINISHED
        elif status.get("started") is True:
            status_value = MatchStatus.LIVE
        score_str = status.get("scoreStr")
        if isinstance(score_str, str) and " - " in score_str:
            left, _, right = score_str.partition(" - ")
            left_int = _to_int(left)
            right_int = _to_int(right)
            if left_int is not None:
                home_score = left_int
            if right_int is not None:
                away_score = right_int
    return Match(
        id=match_id,
        league_id=league_id,
        season=season,
        home_team_id=home_team_id,
        away_team_id=away_team_id,
        kickoff=kickoff,
        status=status_value,
        home_score=home_score,
        away_score=away_score,
        competition=None,
        round=_to_int(item.get("round")),
    )


def parse_standings(raw: Any) -> list[Standing]:
    """Parse a raw standings payload into a list of :class:`Standing`.

    The payload may be a list of items or a dict with a ``data`` list.
    Items missing any required key (``league_id``, ``season``,
    ``team_id``, ``position``) are skipped. The real SSR league
    payload (``table[0].data.table.all`` rows) is also supported.
    """
    if isinstance(raw, dict):
        rows = _ssr_standings_rows(raw)
        if rows is not None:
            ctx = _ssr_context(raw)
            if ctx is None:
                raise RuntimeError(
                    "SSR standings payload found but league context "
                    "(details.id / details.selectedSeason) is missing"
                )
            result: list[Standing] = []
            for item in rows:
                standing = _ssr_row_to_standing(item, ctx[0], ctx[1])
                if standing.team_id is not None and standing.position is not None:
                    result.append(standing)
            return result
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
    """Parse a raw league/team fixture payload into a list of :class:`Match`.

    The real SSR league payload (``fixtures.allMatches``) is also
    supported.
    """
    if isinstance(raw, dict):
        items = _ssr_fixture_items(raw)
        if items is not None:
            ctx = _ssr_context(raw)
            if ctx is None:
                raise RuntimeError(
                    "SSR fixtures payload found but league context "
                    "(details.id / details.selectedSeason) is missing"
                )
            result: list[Match] = []
            for item in items:
                match = _ssr_match_to_match(item, ctx[0], ctx[1])
                if (
                    match is not None
                    and match.id is not None
                    and match.home_team_id is not None
                    and match.away_team_id is not None
                ):
                    result.append(match)
            return result
    return _parse_matches(raw)


def parse_team_fixtures(raw: Any) -> list[Match]:
    """Parse a raw team fixture payload into a list of :class:`Match`."""
    return _parse_matches(raw)


def _entity_body(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Unwrap the SSR ``fallback`` wrapper (exactly one dict value).

    Returns ``None`` when the wrapper has zero or multiple dict
    values, or when no ``details`` dict is present.
    """
    if isinstance(raw, dict) and isinstance(raw.get("fallback"), dict):
        values = list(raw["fallback"].values())
        if len(values) != 1 or not isinstance(values[0], dict):
            return None
        raw = values[0]
    details = raw.get("details")
    if isinstance(details, dict):
        return details
    return raw


def _entity_id(raw: dict[str, Any], body: dict[str, Any], fallback: Any) -> int | None:
    """Resolve an entity id from ``body``, ``raw``, then ``fallback``."""
    for candidate in (body.get("id"), body.get("leagueId"), raw.get("id"), fallback):
        value = _to_int(candidate)
        if value is not None:
            return value
    return None


def _entity_name(body: dict[str, Any], raw: dict[str, Any]) -> str | None:
    """Resolve an entity name: body.name, body.leagueName, raw.name."""
    if isinstance(body.get("name"), str):
        return body["name"]
    if isinstance(body.get("leagueName"), str):
        return body["leagueName"]
    if isinstance(raw.get("name"), str):
        return raw["name"]
    return None


def _entity_short_name(body: dict[str, Any], raw: dict[str, Any]) -> str | None:
    """Resolve a short name from a ``shortName`` string only."""
    for source in (body, raw):
        if isinstance(source, dict) and isinstance(source.get("shortName"), str):
            return source["shortName"]
    return None


def _table_ccode(sources: tuple[dict[str, Any], ...]) -> str | None:
    """Find ``ccode`` in ``table[0].data`` across the given sources."""
    for source in sources:
        if not isinstance(source, dict):
            continue
        table = source.get("table")
        if not isinstance(table, list) or not table:
            continue
        entry = table[0]
        if not isinstance(entry, dict):
            continue
        data = entry.get("data")
        if not isinstance(data, dict):
            continue
        ccode = data.get("ccode")
        if isinstance(ccode, str):
            return ccode
    return None


def _entity_country(
    body: dict[str, Any], raw: dict[str, Any], via_table: bool
) -> str | None:
    """Resolve a country, optionally falling back to the table ccode."""
    if isinstance(body.get("country"), str):
        return body["country"]
    if via_table:
        ccode = _table_ccode((raw, body))
        if ccode is not None:
            return ccode
    if isinstance(body.get("ccode"), str):
        return body["ccode"]
    if isinstance(raw.get("country"), str):
        return raw["country"]
    return None


def _entity_logo_from_id(id_value: int | None, kind: str) -> str | None:
    """Derive the entity logo URL from its id."""
    if id_value is None:
        return None
    if kind == "league":
        return f"https://images.fotmob.com/image_resources/logo/leaguelogo/{id_value}.png"
    return f"https://images.fotmob.com/image_resources/teamlogo/{id_value}.png"


def _entity_logo_fallback(sources: tuple[dict[str, Any], ...]) -> str | None:
    """Safety net: use an explicit ``logo`` value when no id is known."""
    for source in sources:
        if isinstance(source, dict) and isinstance(source.get("logo"), str):
            return source["logo"]
    return None


def parse_league(raw: Any, league_id: int | None = None) -> League | None:
    """Parse a raw league payload into a :class:`League`, or ``None``."""
    if not isinstance(raw, dict):
        return None
    body = _entity_body(raw)
    if body is None:
        return None
    resolved_id = _entity_id(raw, body, league_id)
    name = _entity_name(body, raw)
    if resolved_id is None or name is None:
        return None
    logo = _entity_logo_from_id(resolved_id, "league")
    if logo is None:
        logo = _entity_logo_fallback((raw, body))
    return League(
        id=resolved_id,
        name=name,
        country=_entity_country(body, raw, via_table=True),
        logo=logo,
    )


def parse_team(raw: Any, team_id: int | None = None) -> Team | None:
    """Parse a raw team payload into a :class:`Team`, or ``None``."""
    if not isinstance(raw, dict):
        return None
    body = _entity_body(raw)
    if body is None:
        return None
    resolved_id = _entity_id(raw, body, team_id)
    name = _entity_name(body, raw)
    if resolved_id is None or name is None:
        return None
    logo = _entity_logo_from_id(resolved_id, "team")
    if logo is None:
        logo = _entity_logo_fallback((raw, body))
    return Team(
        id=resolved_id,
        name=name,
        short_name=_entity_short_name(body, raw),
        logo=logo,
        country=_entity_country(body, raw, via_table=False),
    )


def parse_player(raw: Any) -> Player | None:
    """Parse a raw player payload into a :class:`Player`, or ``None``.

    The payload may be a top-level dict, or a dict with a ``data``
    dict (the player overview pageProps). An id is required; a
    payload without one is not parseable.
    """
    if not isinstance(raw, dict):
        return None
    body = raw
    data = raw.get("data")
    if isinstance(data, dict):
        body = data
    resolved_id = _to_int(_first_present(body, "id"))
    if resolved_id is None:
        resolved_id = _to_int(_first_present(raw, "id"))
    name = _first_str(body, "name")
    if name is None:
        name = _first_str(raw, "name")
    if resolved_id is None or name is None:
        return None
    short_name = _first_str(body, "shortName")
    if short_name is None:
        short_name = _first_str(raw, "shortName")
    country = _first_str(body, "country")
    if country is None:
        country = _first_str(raw, "country")
    return Player(
        id=resolved_id,
        name=name,
        short_name=short_name,
        country=country,
    )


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
    if isinstance(raw, dict):
        details = raw.get("details")
        if isinstance(details, dict):
            for key in ("selectedSeason", "latestSeason"):
                value = details.get(key)
                if isinstance(value, str) and value:
                    return value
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
        if not isinstance(item, dict):
            continue
        if item.get("type") not in (None, "player"):
            continue
        suggestions.append(item)
    return suggestions
