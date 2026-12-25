"""Tests for the ingest orchestration in fbd.ingest."""

import asyncio
import contextlib
import json
import sqlite3
from pathlib import Path

from fbd import ingest as ingest_mod
from fbd import store
from fbd.ingest import IngestOptions, _parse_today_matches

FIXTURES_DIR = Path(__file__).parent / "fixtures"
SEASON = "2026/2027"

STANDINGS_RAW = [
    {
        "league_id": 47,
        "season": SEASON,
        "team_id": 1,
        "position": 1,
        "played": 5,
        "won": 3,
        "drawn": 1,
        "lost": 1,
        "gf": 10,
        "ga": 5,
        "points": 10,
    },
    {
        "league_id": 47,
        "season": SEASON,
        "team_id": 2,
        "position": 2,
        "played": 5,
        "won": 2,
        "drawn": 2,
        "lost": 1,
        "gf": 8,
        "ga": 4,
        "points": 8,
    },
]

FIXTURES_RAW = [
    {
        "id": 900,
        "league_id": 47,
        "season": SEASON,
        "home_team_id": 1,
        "away_team_id": 2,
        "kickoff": "2026-08-01T15:00:00Z",
        "status": "scheduled",
    }
]

TEAMS = {
    1: {"id": 1, "name": "Arsenal"},
    2: {"id": 2, "name": "Chelsea"},
}

TEAM_STATS = [
    {"team_id": 1, "league_id": 47, "season": SEASON, "goals": 5},
    {"team_id": 2, "league_id": 47, "season": SEASON, "goals": 3},
]

PLAYER_STATS = [
    {"player_id": 10, "league_id": 47, "season": SEASON, "goals": 7},
    {"player_id": 11, "league_id": 47, "season": SEASON, "goals": 2},
]

TODAY_RAW = {
    "matches": [
        {
            "id": "9001",
            "home": {"id": "1"},
            "away": {"id": "2"},
            "kickoff": "2026-12-24T15:00:00Z",
            "status": "live",
            "homeScore": 1,
            "awayScore": 1,
        }
    ],
    "MatchDayLeague": [{"id": 999, "primaryId": 47}],
}


def _load_fixture(name):
    with open(FIXTURES_DIR / name) as handle:
        return json.load(handle)


LEAGUE_RAW = _load_fixture("league_info.json")


class FakeClient:
    """Minimal stand-in for FotMobClient covering the fetchers used."""

    def __init__(self):
        self.get_league_queue = []
        self.teams = {}
        self.team_stats = {}
        self.players = {}
        self.today_payload = None

    async def get_league(self, league_id, ccode3=None):
        return self.get_league_queue.pop(0)

    async def get_league_current_season(self, league_id):
        return SEASON

    async def get_team(self, team_id, ccode3=None):
        return self.teams[team_id]

    async def get_team_stats(self, team_id, tournament_id, is_team_sub_tab=False):
        return self.team_stats.get(team_id, [])

    async def player_stats(self, player_id, season_id="0-1", is_first_season=False):
        return self.players.get(player_id, [])

    async def get_player(self, player_id):
        return {"data": {"id": player_id, "name": f"Player {player_id}"}}

    async def todays_games(self, timezone="Europe/London", ccode3="GBR"):
        return self.today_payload


def make_fake():
    fake = FakeClient()
    fake.get_league_queue = [LEAGUE_RAW, STANDINGS_RAW, FIXTURES_RAW]
    fake.teams = TEAMS
    fake.team_stats = {1: [TEAM_STATS[0]], 2: [TEAM_STATS[1]]}
    fake.players = {10: [PLAYER_STATS[0]], 11: [PLAYER_STATS[1]]}
    fake.today_payload = TODAY_RAW
    return fake


def install_fake(monkeypatch, fake):
    @contextlib.asynccontextmanager
    async def cm():
        yield fake

    monkeypatch.setattr(ingest_mod, "create_fotmob_client", cm)


def run_ingest(monkeypatch, fake, options, leagues=(47,)):
    install_fake(monkeypatch, fake)
    return asyncio.run(ingest_mod.ingest(leagues, options))


def table_count(db, table):
    with sqlite3.connect(db) as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_parse_today_matches():
    matches = _parse_today_matches(TODAY_RAW)
    assert len(matches) == 1
    m = matches[0]
    assert m.id == 9001
    assert m.league_id == 47
    assert m.season is None
    assert (m.home_team_id, m.away_team_id) == (1, 2)
    assert m.status.value == "live"
    assert (m.home_score, m.away_score) == (1, 1)


def test_ingest_happy_path(monkeypatch, tmp_path):
    db = tmp_path / "t.db"
    store.init_db(db)
    options = IngestOptions(
        db=str(db),
        include_stats=True,
        include_today=True,
        player_ids=[10, 11],
    )
    result = run_ingest(monkeypatch, make_fake(), options)
    assert result.errors == []
    assert result.counts == {
        "get_league": 1,
        "get_league_current_season": 1,
        "standings": 2,
        "get_league_fixtures": 1,
        "get_team": 2,
        "get_player": 2,
        "get_team_stats": 2,
        "player_stats": 2,
        "todays_games": 1,
    }
    assert len(store.get_leagues(db=db)) == 1
    assert len(store.get_standings_for_league(47, SEASON, db=db)) == 2
    assert len(store.get_matches_for_league(47, SEASON, db=db)) == 1
    assert len(store.get_live_matches(db=db)) == 1
    assert len(store.get_team_stats(1, 47, SEASON, db=db)) == 1
    assert len(store.get_player_stats(47, SEASON, db=db)) == 2
    assert len(store.get_players(db=db)) == 2
    assert table_count(db, "teams") == 2
    assert table_count(db, "team_leagues") == 2
    assert table_count(db, "player_stats") == 2
    assert table_count(db, "players") == 2
    assert table_count(db, "ingest_log") == 9


def test_ingest_idempotent(monkeypatch, tmp_path):
    db = tmp_path / "t.db"
    store.init_db(db)
    options = IngestOptions(
        db=str(db),
        include_stats=True,
        include_today=True,
        player_ids=[10, 11],
    )
    run_ingest(monkeypatch, make_fake(), options)
    tables = ("leagues", "teams", "team_leagues", "matches", "standings",
              "team_stats", "player_stats", "players")
    counts_after_first = {table: table_count(db, table) for table in tables}
    run_ingest(monkeypatch, make_fake(), options)
    counts_after_second = {table: table_count(db, table) for table in tables}
    assert counts_after_first == counts_after_second


class FailingTeamClient(FakeClient):
    async def get_team(self, team_id, ccode3=None):
        if team_id == 2:
            raise RuntimeError("boom")
        return await super().get_team(team_id, ccode3=ccode3)


def test_ingest_partial_failure(monkeypatch, tmp_path):
    db = tmp_path / "t.db"
    store.init_db(db)
    options = IngestOptions(db=str(db), include_stats=True, player_ids=[10])
    fake = make_fake()
    fake.__class__ = FailingTeamClient
    result = run_ingest(monkeypatch, fake, options)
    assert len(result.errors) == 1
    err = result.errors[0]
    assert err.league_id == 47
    assert err.method == "get_team"
    assert "boom" in err.message
    assert result.counts["get_team"] == 0
    # Other steps still ran.
    assert result.counts["standings"] == 2
    assert result.counts["get_league_fixtures"] == 1
    # The failing step logged an error row.
    with sqlite3.connect(db) as conn:
        row = conn.execute(
            "SELECT status, error FROM ingest_log WHERE method = 'get_team'"
        ).fetchone()
    assert row is not None and row[0] == "error" and "boom" in row[1]


class BadPlayerClient(FakeClient):
    async def get_player(self, player_id):
        return {"data": {"name": "No Id"}}


def test_ingest_player_ids_stores_players(monkeypatch, tmp_path):
    db = tmp_path / "t.db"
    store.init_db(db)
    options = IngestOptions(db=str(db), player_ids=[10, 11])
    result = run_ingest(monkeypatch, make_fake(), options)
    assert result.errors == []
    assert result.counts["get_player"] == 2
    # The player details step runs even without --include-stats.
    assert "player_stats" not in result.counts
    players = store.get_players(db=db)
    assert len(players) == 2
    assert {player.id for player in players} == {10, 11}
    assert players[0].name == "Player 10"


def test_ingest_player_ids_parse_failure_isolated(monkeypatch, tmp_path):
    db = tmp_path / "t.db"
    store.init_db(db)
    options = IngestOptions(db=str(db), player_ids=[10])
    fake = make_fake()
    fake.__class__ = BadPlayerClient
    result = run_ingest(monkeypatch, fake, options)
    assert len(result.errors) == 1
    err = result.errors[0]
    assert err.league_id == 47
    assert err.method == "get_player"
    assert "parse_player failed for player 10" in err.message
    assert result.counts["get_player"] == 0
    assert store.get_players(db=db) == []


def test_ingest_dry_run_performs_no_writes(monkeypatch, tmp_path):
    db_path = tmp_path / "dry.db"
    options = IngestOptions(
        db=str(db_path),
        dry_run=True,
        include_stats=True,
        include_today=True,
        player_ids=[10],
    )
    result = run_ingest(monkeypatch, make_fake(), options)
    assert result.errors == []
    assert result.counts["standings"] == 2
    assert not db_path.exists()
