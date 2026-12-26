"""Ingest orchestration: FotMob fetch -> normalize -> store.

The orchestration walks a list of leagues and, for each league,
fetches league info, the current season, standings, fixtures for that
season, team details for the involved teams, optional team/player
stats and (optionally) today's matches. Every step is isolated: a
failing step is recorded in the ingest log and in
:class:`IngestResult.errors`, and the run continues with the next
step.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from . import fetchers, normalize, store
from .client import create_fotmob_client
from .models import Match, Standing

__all__ = [
    "IngestError",
    "IngestOptions",
    "IngestResult",
    "_parse_today_matches",
    "ingest",
]


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------


@dataclass
class IngestOptions:
    """Options for :func:`ingest`."""

    dry_run: bool = False
    include_stats: bool = False
    include_today: bool = False
    db: str | None = None
    player_ids: list[int] = field(default_factory=list)


@dataclass
class IngestError:
    """One failed step of one league."""

    league_id: int | None
    method: str
    message: str
    error_type: str | None = None
    http_status: int | None = None


@dataclass
class IngestResult:
    """Outcome of one ingest run."""

    counts: dict[str, int]
    errors: list[IngestError]
    started_at: datetime
    finished_at: datetime

    @property
    def duration(self) -> float:
        return (self.finished_at - self.started_at).total_seconds()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _append_unique(ids: list[int], value: int | None) -> None:
    """Append ``value`` to ``ids`` unless it is None or already present."""
    if value is None or value in ids:
        return
    ids.append(value)


def _team_ids_from(rows: list[Standing], matches: list[Match]) -> list[int]:
    """Collect the ordered unique team ids from standings and matches."""
    ids: list[int] = []
    for standing in rows:
        _append_unique(ids, standing.team_id)
    for match in matches:
        if match.home_team_id is not None:
            _append_unique(ids, match.home_team_id)
        if match.away_team_id is not None:
            _append_unique(ids, match.away_team_id)
    return ids


async def _execute_step(
    league_id: int,
    method: str,
    fn: Callable[[], Awaitable[int]],
    options: IngestOptions,
    counts: dict[str, int],
    errors: list[IngestError],
) -> int:
    """Run one ingest step in isolation.

    On success the step count is stored in ``counts[method]`` and an
    ``ok`` ingest_log row is recorded (unless ``dry_run``). On failure
    ``counts[method]`` is set to 0, an ``IngestError`` is appended and
    an ``error`` ingest_log row is recorded (unless ``dry_run``).
    """
    started = datetime.now(UTC)
    count = 0
    error: str | None = None
    try:
        count = await fn()
    except Exception as exc:  # noqa: BLE001 - isolated step failure
        error = str(exc)
    finished = datetime.now(UTC)
    if not options.dry_run:
        store.record_ingest(
            source="fotmob",
            method=method,
            started_at=started.isoformat(),
            finished_at=finished.isoformat(),
            status="ok" if error is None else "error",
            records=0 if error is not None else count,
            error=error,
            db=options.db,
        )
    if error is not None:
        counts[method] = 0
        errors.append(
            IngestError(league_id=league_id, method=method, message=error)
        )
        return 0
    counts[method] = count
    return count


# ---------------------------------------------------------------------------
# Today's matches (undocumented date-feed payload)
# ---------------------------------------------------------------------------

_TODAY_ITEM_KEYS = ("matches", "items", "results", "data")


def _parse_today_items(raw: Any) -> list[Any]:
    """Extract the list of match items from the date-feed payload."""
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        for key in _TODAY_ITEM_KEYS:
            value = raw.get(key)
            if isinstance(value, list):
                return value
    return []


def _parse_today_matchday_leagues(raw: Any) -> list[Any]:
    """Extract the ``MatchDayLeague`` entries from the date-feed payload."""
    if not isinstance(raw, dict):
        return []
    entries = raw.get("MatchDayLeague")
    if isinstance(entries, list):
        return entries
    return []


def _parse_today_league_map(raw: Any) -> dict[int, int]:
    """Map each ``MatchDayLeague`` id to its ``primaryId``."""
    mapping: dict[int, int] = {}
    for entry in _parse_today_matchday_leagues(raw):
        if not isinstance(entry, dict):
            continue
        key = normalize._to_int(entry.get("id"))
        value = normalize._to_int(entry.get("primaryId"))
        if key is not None and value is not None:
            mapping[key] = value
    return mapping


def _parse_today_item_league_id(
    item: dict[str, Any], league_map: dict[int, int]
) -> int | None:
    """Resolve the league id for one date-feed match item."""
    if "matchDayLeague" not in item:
        # Tolerant fallback: a payload with a single day league applies
        # to all of its items (items without their own reference).
        values = set(league_map.values())
        if len(values) == 1:
            return next(iter(values))
        return None
    ref = item.get("matchDayLeague")
    if isinstance(ref, dict):
        ref = ref.get("id")
    if ref is not None:
        key = normalize._to_int(ref)
        if key is not None and key in league_map:
            return league_map[key]
    # The item has a matchDayLeague reference that does not resolve.
    return None


def _parse_today_match(item: dict[str, Any], league_id: int) -> Match | None:
    """Map one date-feed match item to a :class:`Match` (season is None)."""
    match_id = normalize._to_int(item.get("id"))
    if match_id is None:
        return None
    home_team_id = normalize._to_int(item.get("home_team_id"))
    if home_team_id is None:
        home = item.get("home")
        if isinstance(home, dict):
            home_team_id = normalize._to_int(home.get("id"))
    away_team_id = normalize._to_int(item.get("away_team_id"))
    if away_team_id is None:
        away = item.get("away")
        if isinstance(away, dict):
            away_team_id = normalize._to_int(away.get("id"))
    if (
        match_id is None
        or league_id is None
        or home_team_id is None
        or away_team_id is None
    ):
        return None
    return Match(
        id=match_id,
        league_id=league_id,
        season=None,
        home_team_id=home_team_id,
        away_team_id=away_team_id,
        kickoff=normalize._first_str(item, "kickoff", "utcTime", "startTime"),
        status=normalize._parse_status(normalize._first_present(item, "status")),
        home_score=normalize._to_int(
            normalize._first_present(item, "homeScore", "home_score")
        ),
        away_score=normalize._to_int(
            normalize._first_present(item, "awayScore", "away_score")
        ),
        competition=normalize._first_str(item, "competition", "competitionName"),
        round=normalize._to_int(
            normalize._first_present(item, "round", "roundNumber", "round_id")
        ),
    )


def _parse_today_matches(raw: Any) -> list[Match]:
    """Parse the undocumented "today's matches" payload."""
    items = _parse_today_items(raw)
    league_map = _parse_today_league_map(raw)
    matches: list[Match] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        league_id = _parse_today_item_league_id(item, league_map)
        if league_id is None:
            continue
        match = _parse_today_match(item, league_id)
        if match is not None:
            matches.append(match)
    return matches


# ---------------------------------------------------------------------------
# Ingest
# ---------------------------------------------------------------------------


async def _ingest_league(
    league_id: int,
    client: Any,
    options: IngestOptions,
    counts: dict[str, int],
    errors: list[IngestError],
) -> None:
    """Run all steps for one league."""
    db = options.db
    season: str | None = None
    rows: list[Standing] = []
    matches: list[Match] = []
    team_ids: list[int] = []

    async def run_step(method: str, fn: Callable[[], Awaitable[int]]) -> None:
        await _execute_step(league_id, method, fn, options, counts, errors)

    async def step_get_league() -> int:
        raw = await fetchers.get_league(client, league_id)
        league = normalize.parse_league(raw, league_id=league_id)
        if league is None:
            raise RuntimeError(f"parse_league failed for league {league_id}")
        if not options.dry_run:
            store.save_league(league, db=db)
        return 1

    await run_step("get_league", step_get_league)

    async def step_current_season() -> int:
        nonlocal season
        season = await fetchers.get_league_current_season(client, league_id)
        if not season:
            raise RuntimeError(
                f"could not determine current season for league {league_id}"
            )
        return 1

    await run_step("get_league_current_season", step_current_season)

    async def step_standings() -> int:
        nonlocal rows
        rows = await fetchers.standings(client, league_id)
        for standing in rows:
            if not options.dry_run:
                store.save_standing(standing, db=db)
        return len(rows)

    await run_step("standings", step_standings)

    async def step_fixtures() -> int:
        nonlocal matches
        matches = await fetchers.get_league_fixtures(client, league_id, season)
        for match in matches:
            if not options.dry_run:
                store.save_match(match, db=db)
        return len(matches)

    await run_step("get_league_fixtures", step_fixtures)

    team_ids = _team_ids_from(rows, matches)

    async def step_teams() -> int:
        for team_id in team_ids:
            raw = await fetchers.get_team(client, team_id)
            team = normalize.parse_team(raw, team_id=team_id)
            if team is None:
                raise RuntimeError(f"parse_team failed for team {team_id}")
            if not options.dry_run:
                store.save_team(team, db=db)
                store.save_team_league(team_id, league_id, db=db)
        return len(team_ids)

    await run_step("get_team", step_teams)

    if options.player_ids:

        async def step_player_details() -> int:
            total = 0
            for player_id in options.player_ids:
                raw = await fetchers.get_player(client, player_id)
                player = normalize.parse_player(raw)
                if player is None:
                    raise RuntimeError(
                        f"parse_player failed for player {player_id}"
                    )
                if not options.dry_run:
                    store.save_player(player, db=db)
                total += 1
            return total

        await run_step("get_player", step_player_details)

    if options.include_stats:

        async def step_team_stats() -> int:
            total = 0
            for team_id in team_ids:
                stats_list = await fetchers.get_team_stats(
                    client, team_id, tournament_id=league_id
                )
                for stat in stats_list:
                    stat_season = (
                        stat.season if stat.season is not None else season
                    )
                    if not stat_season:
                        # No season (current-season step failed) for a
                        # stat that does not carry one: skip the row.
                        continue
                    if not options.dry_run:
                        store.save_team_stat(
                            team_id=stat.team_id,
                            league_id=(
                                stat.league_id
                                if stat.league_id is not None
                                else league_id
                            ),
                            season=stat_season,
                            raw=stat.raw,
                            db=db,
                        )
                total += len(stats_list)
            return total

        await run_step("get_team_stats", step_team_stats)

    if options.include_stats:

        async def step_players() -> int:
            total = 0
            for player_id in options.player_ids:
                stats_list = await fetchers.player_stats(
                    client, player_id, season_id=season
                )
                for stat in stats_list:
                    stat_season = (
                        stat.season if stat.season is not None else season
                    )
                    if not stat_season:
                        # No season (current-season step failed) for a
                        # stat that does not carry one: skip the row.
                        continue
                    if not options.dry_run:
                        store.save_player_stat(
                            player_id=stat.player_id,
                            league_id=(
                                stat.league_id
                                if stat.league_id is not None
                                else league_id
                            ),
                            season=stat_season,
                            raw=stat.raw,
                            db=db,
                        )
                total += len(stats_list)
            return total

        await run_step("player_stats", step_players)

    if options.include_today:

        async def step_today() -> int:
            raw = await fetchers.todays_games(client)
            today_matches = _parse_today_matches(raw)
            for match in today_matches:
                if not options.dry_run:
                    store.save_match(match, db=db)
            return len(today_matches)

        await run_step("todays_games", step_today)


async def ingest(
    leagues: Iterable[int | str],
    options: IngestOptions | None = None,
) -> IngestResult:
    """Ingest the given leagues.

    Args:
        leagues: league ids (ints or numeric strings).
        options: run options (defaults to :class:`IngestOptions`).

    Returns:
        The :class:`IngestResult` for the run.
    """
    if options is None:
        options = IngestOptions()
    league_ids: list[int] = []
    for item in leagues:
        if isinstance(item, int):
            league_ids.append(item)
        else:
            league_ids.append(int(item))
    counts: dict[str, int] = {}
    errors: list[IngestError] = []
    started_at = datetime.now(UTC)
    async with create_fotmob_client() as client:
        for league_id in league_ids:
            await _ingest_league(league_id, client, options, counts, errors)
    finished_at = datetime.now(UTC)
    return IngestResult(
        counts=counts,
        errors=errors,
        started_at=started_at,
        finished_at=finished_at,
    )
