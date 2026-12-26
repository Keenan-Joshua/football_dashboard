"""SQLite schema + repository for the fbd package.

The schema is defined by :data:`_SCHEMA` and applied by :func:`init_db`
(idempotent). Repository helpers operate on a database path or an open
connection; when ``db`` is ``None`` the default path from
:mod:`fbd.config` is used.

Connection ownership: when ``db`` is an open :class:`sqlite3.Connection`
it is used as-is (the caller owns the connection and any open
transaction). Otherwise the helper opens the connection, commits on
success, rolls back on error, and closes it.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import config
from .models import League, Match, MatchStatus, Player, PlayerStat, Standing, Team

__all__ = [
    "get_all_teams",
    "get_last_ingest",
    "get_leagues",
    "get_live_matches",
    "get_matches_for_league",
    "get_player_stats",
    "get_players",
    "get_seasons",
    "get_standings_for_league",
    "get_team_stats",
    "get_teams_for_league",
    "init_db",
    "record_ingest",
    "save_league",
    "save_match",
    "save_player",
    "save_player_stat",
    "save_standing",
    "save_team",
    "save_team_league",
    "save_team_stat",
    "top_assists",
    "top_scorers",
]

# Path arguments accepted by the repository helpers: a filesystem path
# (str or Path) or an open sqlite3 connection.
DBArg = str | Path | sqlite3.Connection

# Candidate keys (in order) for the "goals" / "assists" values found in
# raw player-stat payloads.
_GOAL_KEYS = (
    "goals",
    "goalsScored",
    "totalGoals",
    "goalCount",
    "goalsCount",
    "scored",
)
_ASSIST_KEYS = ("assists", "assisted", "totalAssists", "assistsCount")

_MATCH_COLUMNS = (
    "id, league_id, season, home_team_id, away_team_id, kickoff, status, "
    "home_score, away_score, competition, round"
)
_INGEST_COLUMNS = (
    "id, source, method, started_at, finished_at, status, records, error"
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS leagues (
    id INTEGER PRIMARY KEY,
    name TEXT,
    country TEXT,
    logo TEXT
);
CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY,
    name TEXT,
    short_name TEXT,
    logo TEXT,
    country TEXT
);
CREATE TABLE IF NOT EXISTS team_leagues (
    team_id INTEGER,
    league_id INTEGER,
    PRIMARY KEY (team_id, league_id)
);
CREATE TABLE IF NOT EXISTS players (
    id INTEGER PRIMARY KEY,
    name TEXT,
    short_name TEXT,
    country TEXT
);
CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY,
    league_id INTEGER,
    season TEXT,
    home_team_id INTEGER,
    away_team_id INTEGER,
    kickoff TEXT,
    status TEXT,
    home_score INTEGER,
    away_score INTEGER,
    competition TEXT,
    round INTEGER
);
CREATE TABLE IF NOT EXISTS standings (
    league_id INTEGER,
    season TEXT,
    team_id INTEGER,
    position INTEGER,
    played INTEGER,
    won INTEGER,
    drawn INTEGER,
    lost INTEGER,
    gf INTEGER,
    ga INTEGER,
    gd INTEGER,
    points INTEGER,
    form TEXT,
    PRIMARY KEY (league_id, season, team_id)
);
CREATE TABLE IF NOT EXISTS team_stats (
    team_id INTEGER,
    league_id INTEGER,
    season TEXT,
    raw TEXT,
    PRIMARY KEY (team_id, league_id, season)
);
CREATE TABLE IF NOT EXISTS player_stats (
    player_id INTEGER,
    league_id INTEGER,
    season TEXT,
    raw TEXT,
    PRIMARY KEY (player_id, league_id, season)
);
CREATE TABLE IF NOT EXISTS ingest_log (
    id INTEGER PRIMARY KEY,
    source TEXT,
    method TEXT,
    started_at TEXT,
    finished_at TEXT,
    status TEXT,
    records INTEGER,
    error TEXT
);
CREATE INDEX IF NOT EXISTS idx_matches_league_season_kickoff
    ON matches (league_id, season, kickoff);
CREATE INDEX IF NOT EXISTS idx_standings_league_season
    ON standings (league_id, season);
CREATE INDEX IF NOT EXISTS idx_team_stats_league_season
    ON team_stats (league_id, season);
CREATE INDEX IF NOT EXISTS idx_player_stats_league_season
    ON player_stats (league_id, season);
CREATE INDEX IF NOT EXISTS idx_team_leagues_league
    ON team_leagues (league_id);
"""


def init_db(path: str | Path) -> None:
    """Create the schema if it does not exist (idempotent).

    Sets ``PRAGMA journal_mode=WAL`` and ``PRAGMA foreign_keys=ON`` on
    the connection used to apply the schema.
    """
    path = Path(path)
    if path.parent != Path("."):
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(_SCHEMA)
    finally:
        conn.close()


@contextmanager
def _connection(db: DBArg | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a connection, honoring the connection-ownership rule.

    If ``db`` is an open connection it is yielded as-is and is not
    committed or closed (the caller owns it). Otherwise a connection
    is opened to ``db`` (or the default path), committed on success,
    rolled back on error, and closed.
    """
    if isinstance(db, sqlite3.Connection):
        yield db
        return
    path = Path(db) if db is not None else Path(config.DB_PATH)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def _first_present(mapping: dict[str, Any], *keys: str) -> Any:
    """Return the first key in ``keys`` present with a non-None value."""
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return None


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


def _status_to_db(status: Any) -> str:
    """Normalize a match status (enum or string) to its DB string."""
    if isinstance(status, MatchStatus):
        return status.value
    if isinstance(status, str):
        for member in MatchStatus:
            if status.strip().lower() in (member.value, member.name.lower()):
                return member.value
        return status
    return MatchStatus.SCHEDULED.value


def _status_from_db(value: Any) -> MatchStatus:
    """Map a stored status string back to a :class:`MatchStatus`."""
    if isinstance(value, MatchStatus):
        return value
    if isinstance(value, str):
        for member in MatchStatus:
            if value.strip().lower() in (member.value, member.name.lower()):
                return member
    return MatchStatus.SCHEDULED


def _form_to_db(form: list[str] | None) -> str | None:
    """Serialize a standings ``form`` list to JSON text."""
    if form is None:
        return None
    if isinstance(form, str):
        return form
    return json.dumps(list(form))


def _form_from_db(value: Any) -> list[str] | None:
    """Parse a stored form value back into a list of strings."""
    if value is None:
        return None
    if isinstance(value, list):
        return list(value)
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return value
        if isinstance(parsed, list):
            return parsed
    return None


def _raw_to_text(raw: Any) -> str | None:
    """Serialize a raw stat payload for storage in the ``raw`` column."""
    if raw is None:
        return None
    if isinstance(raw, str):
        return raw
    return json.dumps(raw)


def _parse_raw(raw: Any) -> Any:
    """Parse a stored ``raw`` column value (JSON text or already-native)."""
    if raw is None or isinstance(raw, (dict, list, int, float, bool)):
        return raw
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return None
    return None


def _payload_items(payload: Any) -> list[dict[str, Any]]:
    """Normalize a parsed stat payload into a list of dict items."""
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
        return [payload]
    return []


def _find_metric(item: dict[str, Any], keys: tuple[str, ...]) -> int | None:
    """Extract a count value for ``keys`` from a player-stat item."""
    value = _first_present(item, *keys)
    if value is None:
        for key in ("stats", "data"):
            nested = item.get(key)
            if isinstance(nested, dict):
                value = _first_present(nested, *keys)
                break
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    if isinstance(value, str):
        return _to_int(value)
    return None


def _row_to_league(row: sqlite3.Row) -> League:
    """Map a leagues row to a :class:`League`."""
    return League(
        id=row["id"],
        name=row["name"],
        country=row["country"],
        logo=row["logo"],
    )


def _row_to_team(row: sqlite3.Row) -> Team:
    """Map a teams row to a :class:`Team`."""
    return Team(
        id=row["id"],
        name=row["name"],
        short_name=row["short_name"],
        logo=row["logo"],
        country=row["country"],
    )


def _row_to_player(row: sqlite3.Row) -> Player:
    """Map a players row to a :class:`Player`."""
    return Player(
        id=row["id"],
        name=row["name"],
        short_name=row["short_name"],
        country=row["country"],
    )


def _row_to_match(row: sqlite3.Row) -> Match:
    """Map a matches row to a :class:`Match`."""
    return Match(
        id=row["id"],
        league_id=row["league_id"],
        season=row["season"],
        home_team_id=row["home_team_id"],
        away_team_id=row["away_team_id"],
        kickoff=row["kickoff"],
        status=_status_from_db(row["status"]),
        home_score=row["home_score"],
        away_score=row["away_score"],
        competition=row["competition"],
        round=row["round"],
    )


def _row_to_standing(row: sqlite3.Row) -> Standing:
    """Map a standings row to a :class:`Standing`."""
    return Standing(
        league_id=row["league_id"],
        season=row["season"],
        team_id=row["team_id"],
        position=row["position"],
        played=row["played"],
        won=row["won"],
        drawn=row["drawn"],
        lost=row["lost"],
        gf=row["gf"],
        ga=row["ga"],
        gd=row["gd"],
        points=row["points"],
        form=_form_from_db(row["form"]),
    )


def save_league(league: League, db: DBArg | None = None) -> None:
    """Insert or update a league keyed on ``id``."""
    with _connection(db) as conn:
        conn.execute(
            """
            INSERT INTO leagues (id, name, country, logo)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                country = excluded.country,
                logo = excluded.logo
            """,
            (league.id, league.name, league.country, league.logo),
        )


def save_team(team: Team, db: DBArg | None = None) -> None:
    """Insert or update a team keyed on ``id``."""
    with _connection(db) as conn:
        conn.execute(
            """
            INSERT INTO teams (id, name, short_name, logo, country)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                short_name = excluded.short_name,
                logo = excluded.logo,
                country = excluded.country
            """,
            (team.id, team.name, team.short_name, team.logo, team.country),
        )


def save_player(player: Player, db: DBArg | None = None) -> None:
    """Insert or update a player keyed on ``id``."""
    with _connection(db) as conn:
        conn.execute(
            """
            INSERT INTO players (id, name, short_name, country)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                short_name = excluded.short_name,
                country = excluded.country
            """,
            (player.id, player.name, player.short_name, player.country),
        )


def save_team_league(team_id: int, league_id: int, db: DBArg | None = None) -> None:
    """Insert or update a team/league association."""
    with _connection(db) as conn:
        conn.execute(
            """
            INSERT INTO team_leagues (team_id, league_id)
            VALUES (?, ?)
            ON CONFLICT(team_id, league_id) DO UPDATE SET
                team_id = excluded.team_id,
                league_id = excluded.league_id
            """,
            (team_id, league_id),
        )


def save_match(match: Match, db: DBArg | None = None) -> None:
    """Insert or update a match keyed on ``id``."""
    with _connection(db) as conn:
        conn.execute(
            f"INSERT INTO matches ({_MATCH_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(id) DO UPDATE SET "
            "league_id = excluded.league_id, "
            "season = COALESCE(excluded.season, matches.season), "
            "home_team_id = excluded.home_team_id, "
            "away_team_id = excluded.away_team_id, "
            "kickoff = excluded.kickoff, "
            "status = excluded.status, "
            "home_score = excluded.home_score, "
            "away_score = excluded.away_score, "
            "competition = excluded.competition, "
            "round = excluded.round",
            (
                match.id,
                match.league_id,
                match.season,
                match.home_team_id,
                match.away_team_id,
                match.kickoff,
                _status_to_db(match.status),
                match.home_score,
                match.away_score,
                match.competition,
                match.round,
            ),
        )


def save_standing(standing: Standing, db: DBArg | None = None) -> None:
    """Insert or update a standing keyed on (league_id, season, team_id)."""
    with _connection(db) as conn:
        conn.execute(
            """
            INSERT INTO standings (
                league_id, season, team_id, position, played, won, drawn,
                lost, gf, ga, gd, points, form
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(league_id, season, team_id) DO UPDATE SET
                position = excluded.position,
                played = excluded.played,
                won = excluded.won,
                drawn = excluded.drawn,
                lost = excluded.lost,
                gf = excluded.gf,
                ga = excluded.ga,
                gd = excluded.gd,
                points = excluded.points,
                form = excluded.form
            """,
            (
                standing.league_id,
                standing.season,
                standing.team_id,
                standing.position,
                standing.played,
                standing.won,
                standing.drawn,
                standing.lost,
                standing.gf,
                standing.ga,
                standing.gd,
                standing.points,
                _form_to_db(standing.form),
            ),
        )


def save_team_stat(
    *,
    team_id: int,
    league_id: int,
    season: str,
    raw: dict | None = None,
    db: DBArg | None = None,
) -> None:
    """Insert or update a team stat keyed on (team_id, league_id, season)."""
    with _connection(db) as conn:
        conn.execute(
            """
            INSERT INTO team_stats (team_id, league_id, season, raw)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(team_id, league_id, season) DO UPDATE SET
                raw = excluded.raw
            """,
            (team_id, league_id, season, _raw_to_text(raw)),
        )


def save_player_stat(
    *,
    player_id: int,
    league_id: int,
    season: str,
    raw: dict | None = None,
    db: DBArg | None = None,
) -> None:
    """Insert or update a player stat keyed on (player_id, league_id, season)."""
    with _connection(db) as conn:
        conn.execute(
            """
            INSERT INTO player_stats (player_id, league_id, season, raw)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(player_id, league_id, season) DO UPDATE SET
                raw = excluded.raw
            """,
            (player_id, league_id, season, _raw_to_text(raw)),
        )


def record_ingest(
    source: str,
    method: str,
    started_at: str,
    finished_at: str,
    status: str,
    records: int,
    error: str | None = None,
    db: DBArg | None = None,
) -> None:
    """Append a row to the ingest log."""
    with _connection(db) as conn:
        conn.execute(
            f"INSERT INTO ingest_log ({_INGEST_COLUMNS}) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (None, source, method, started_at, finished_at, status, records, error),
        )


def get_leagues(db: DBArg | None = None) -> list[League]:
    """Return all leagues."""
    with _connection(db) as conn:
        rows = conn.execute(
            "SELECT id, name, country, logo FROM leagues"
        ).fetchall()
    return [_row_to_league(row) for row in rows]


def get_teams_for_league(league_id: int, db: DBArg | None = None) -> list[Team]:
    """Return teams linked to a league via team_leagues."""
    with _connection(db) as conn:
        rows = conn.execute(
            "SELECT teams.* FROM teams "
            "JOIN team_leagues ON teams.id = team_leagues.team_id "
            "WHERE team_leagues.league_id = ?",
            (league_id,),
        ).fetchall()
    return [_row_to_team(row) for row in rows]


def get_all_teams(db: DBArg | None = None) -> list[Team]:
    """Return all teams, ordered by id."""
    with _connection(db) as conn:
        rows = conn.execute(
            "SELECT id, name, short_name, logo, country FROM teams ORDER BY id"
        ).fetchall()
    return [_row_to_team(row) for row in rows]


def get_players(db: DBArg | None = None) -> list[Player]:
    """Return all players, ordered by id."""
    with _connection(db) as conn:
        rows = conn.execute(
            "SELECT id, name, short_name, country FROM players ORDER BY id"
        ).fetchall()
    return [_row_to_player(row) for row in rows]


def get_matches_for_league(
    league_id: int,
    season: str,
    *,
    upcoming: bool = False,
    db: DBArg | None = None,
) -> list[Match]:
    """Return matches for one league and season.

    With ``upcoming=True`` only matches whose kickoff is NULL or in
    the future are returned. The filter is applied in Python because
    kickoff strings cannot be compared against ``_now_iso()`` output.
    """
    sql = f"SELECT {_MATCH_COLUMNS} FROM matches WHERE league_id = ? AND season = ?"
    params: list[Any] = [league_id, season]
    sql += " ORDER BY id"
    with _connection(db) as conn:
        rows = conn.execute(sql, params).fetchall()
    matches = [_row_to_match(row) for row in rows]
    if upcoming:
        now = datetime.now(UTC)
        matches = [m for m in matches if _is_upcoming(m, now)]
    return matches


def get_standings_for_league(league_id: int, season: str, db: DBArg | None = None) -> list[Standing]:
    """Return the standings rows for one league and season."""
    with _connection(db) as conn:
        rows = conn.execute(
            "SELECT league_id, season, team_id, position, played, won, drawn, "
            "lost, gf, ga, gd, points, form FROM standings "
            "WHERE league_id = ? AND season = ? ORDER BY position, team_id",
            (league_id, season),
        ).fetchall()
    return [_row_to_standing(row) for row in rows]


def get_team_stats(
    team_id: int, league_id: int, season: str, db: DBArg | None = None
) -> list[dict[str, Any]]:
    """Return the raw stat payloads recorded for one team/season."""
    with _connection(db) as conn:
        rows = conn.execute(
            "SELECT raw FROM team_stats WHERE team_id = ? AND league_id = ? AND season = ?",
            (team_id, league_id, season),
        ).fetchall()
    return [
        item
        for row in rows
        for item in _payload_items(_parse_raw(row["raw"]))
    ]


def get_player_stats(league_id: int, season: str, db: DBArg | None = None) -> list[dict[str, Any]]:
    """Return the raw stat payloads recorded for one league/season."""
    with _connection(db) as conn:
        rows = conn.execute(
            "SELECT raw FROM player_stats WHERE league_id = ? AND season = ?",
            (league_id, season),
        ).fetchall()
    return [
        item
        for row in rows
        for item in _payload_items(_parse_raw(row["raw"]))
    ]


def _now_iso() -> str:
    """Current UTC time as an ISO-8601 string."""
    return datetime.now(UTC).isoformat()


def _parse_kickoff(kickoff: str) -> datetime | None:
    """Parse a kickoff ISO string; ``None`` when it cannot be parsed.

    A trailing ``Z`` is accepted (normalized to ``+00:00``). A naive
    datetime is assumed to be UTC.
    """
    try:
        text = kickoff.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def _is_upcoming(match: Match, now: datetime) -> bool:
    """Return whether a match counts as upcoming.

    A match with a NULL kickoff is always considered upcoming; a
    match with a kickoff counts only when the kickoff parses and is
    at or after ``now``.
    """
    if match.kickoff is None:
        return True
    kickoff = _parse_kickoff(match.kickoff)
    if kickoff is None:
        return False
    return kickoff >= now


def _player_metric_entries(
    league_id: int,
    season: str,
    db: DBArg | None,
    metric_keys: tuple[str, ...],
) -> list[tuple[int, int | None, dict[str, Any]]]:
    """Collect (player_id, metric, item) rows for one league/season.

    ``metric`` is the value of the first matching key in
    ``metric_keys`` (None when absent).
    """
    with _connection(db) as conn:
        rows = conn.execute(
            "SELECT player_id, raw FROM player_stats WHERE league_id = ? AND season = ?",
            (league_id, season),
        ).fetchall()
    entries: list[tuple[int, int | None, dict[str, Any]]] = []
    for row in rows:
        for item in _payload_items(_parse_raw(row["raw"])):
            player_id = _to_int(_first_present(item, "player_id", "playerId", "id"))
            if player_id is None:
                player_id = row["player_id"]
            entries.append((player_id, _find_metric(item, metric_keys), item))
    return entries


def get_seasons(db: DBArg | None = None, league_id: int | None = None) -> list[str]:
    """Return all distinct non-null season labels, sorted descending.

    When ``league_id`` is not None, only seasons that appear in the
    tables for that league are returned.
    """
    branches = (
        "SELECT season FROM matches WHERE season IS NOT NULL",
        "SELECT season FROM standings WHERE season IS NOT NULL",
        "SELECT season FROM team_stats WHERE season IS NOT NULL",
        "SELECT season FROM player_stats WHERE season IS NOT NULL",
    )
    params: list[Any] = []
    if league_id is not None:
        branches = [f"{branch} AND league_id = ?" for branch in branches]
        params = [league_id] * len(branches)
    sql = " UNION ".join(branches) + " ORDER BY season DESC"
    with _connection(db) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [row[0] for row in rows]


def top_scorers(
    league_id: int,
    season: str,
    *,
    limit: int = 5,
    db: DBArg | None = None,
) -> list[PlayerStat]:
    """Return the top scorers (players with the most goals) for a season."""
    entries = _player_metric_entries(league_id, season, db, _GOAL_KEYS)
    entries = [entry for entry in entries if entry[1] is not None]
    entries.sort(
        key=lambda entry: (
            entry[1] is None,
            -(entry[1] if entry[1] is not None else 0),
            entry[0],
        )
    )
    if limit is not None:
        entries = entries[:limit]
    return [
        PlayerStat(player_id=player_id, league_id=league_id, season=season, raw=item)
        for player_id, _metric, item in entries
    ]


def top_assists(
    league_id: int,
    season: str,
    *,
    limit: int = 5,
    db: DBArg | None = None,
) -> list[PlayerStat]:
    """Return the top assistants (players with the most assists) for a season."""
    entries = _player_metric_entries(league_id, season, db, _ASSIST_KEYS)
    entries = [entry for entry in entries if entry[1] is not None]
    entries.sort(
        key=lambda entry: (
            entry[1] is None,
            -(entry[1] if entry[1] is not None else 0),
            entry[0],
        )
    )
    if limit is not None:
        entries = entries[:limit]
    return [
        PlayerStat(player_id=player_id, league_id=league_id, season=season, raw=item)
        for player_id, _metric, item in entries
    ]


def get_live_matches(db: DBArg | None = None) -> list[Match]:
    """Return all live matches."""
    with _connection(db) as conn:
        rows = conn.execute(
            f"SELECT {_MATCH_COLUMNS} FROM matches WHERE status = ?",
            (MatchStatus.LIVE.value,),
        ).fetchall()
    return [_row_to_match(row) for row in rows]


def get_last_ingest(db: DBArg | None = None) -> dict[str, Any] | None:
    """Return the most recent ingest_log row, or None."""
    with _connection(db) as conn:
        row = conn.execute(
            f"SELECT {_INGEST_COLUMNS} FROM ingest_log ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if row is None:
        return None
    return {key: row[key] for key in _INGEST_COLUMNS.split(", ")}
