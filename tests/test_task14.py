"""Tests for PLAN task 14: idempotent refresh + partial-failure behavior."""

import sqlite3

from test_ingest import SEASON, FailingTeamClient, make_fake, run_ingest, table_count

from fbd import store
from fbd.ingest import IngestOptions
from fbd.models import MatchStatus

DATA_TABLES = (
    "leagues",
    "teams",
    "team_leagues",
    "matches",
    "standings",
    "team_stats",
    "player_stats",
    "players",
)

CHANGED_FIXTURES_RAW = [
    {
        "id": 900,
        "league_id": 47,
        "season": SEASON,
        "home_team_id": 1,
        "away_team_id": 2,
        "kickoff": "2026-08-01T15:00:00Z",
        "status": "finished",
        "homeScore": 2,
        "awayScore": 1,
    }
]


def db_counts(db):
    """Row counts for the data tables, keyed by table name."""
    return {table: table_count(db, table) for table in DATA_TABLES}


def make_changed_fixtures_fake():
    """FakeClient whose fixture payload has the changed match data."""
    fake = make_fake()
    fake.get_league_queue[-1] = CHANGED_FIXTURES_RAW
    return fake


def make_failing_team_fake():
    """FakeClient whose get_team raises for team id 2."""
    fake = make_fake()
    fake.__class__ = FailingTeamClient
    return fake


def test_task14_idempotent_refresh_keeps_row_counts(monkeypatch, tmp_path):
    db = tmp_path / "t.db"
    store.init_db(db)
    options = IngestOptions(
        db=str(db),
        include_stats=True,
        include_today=True,
        player_ids=[10, 11],
    )
    run_ingest(monkeypatch, make_fake(), options)
    first = db_counts(db)
    assert first == {
        "leagues": 1,
        "teams": 2,
        "team_leagues": 2,
        "matches": 2,
        "standings": 2,
        "team_stats": 2,
        "player_stats": 2,
        "players": 2,
    }
    run_ingest(monkeypatch, make_fake(), options)
    second = db_counts(db)
    assert second == first


def test_task14_changed_payload_updates_match_in_place(monkeypatch, tmp_path):
    db = tmp_path / "t.db"
    store.init_db(db)
    options = IngestOptions(db=str(db))
    run_ingest(monkeypatch, make_fake(), options)
    matches = store.get_matches_for_league(47, SEASON, db=db)
    assert len(matches) == 1
    assert matches[0].id == 900
    assert matches[0].status is MatchStatus.SCHEDULED
    assert matches[0].home_score is None
    assert matches[0].away_score is None

    result = run_ingest(monkeypatch, make_changed_fixtures_fake(), options)
    assert result.errors == []

    matches = store.get_matches_for_league(47, SEASON, db=db)
    assert len(matches) == 1
    match = matches[0]
    assert match.id == 900
    assert match.status is MatchStatus.FINISHED
    assert (match.home_score, match.away_score) == (2, 1)


def test_task14_forced_fetch_error_preserves_prior_data(monkeypatch, tmp_path):
    db = tmp_path / "t.db"
    store.init_db(db)
    options = IngestOptions(db=str(db))
    run_ingest(monkeypatch, make_fake(), options)
    before = db_counts(db)
    assert before == {
        "leagues": 1,
        "teams": 2,
        "team_leagues": 2,
        "matches": 1,
        "standings": 2,
        "team_stats": 0,
        "player_stats": 0,
        "players": 0,
    }

    result = run_ingest(monkeypatch, make_failing_team_fake(), options)
    assert len(result.errors) == 1
    err = result.errors[0]
    assert err.league_id == 47
    assert err.method == "get_team"
    assert "boom" in err.message
    assert result.counts["get_team"] == 0
    assert result.counts["standings"] == 2
    assert result.counts["get_league_fixtures"] == 1

    with sqlite3.connect(db) as conn:
        row = conn.execute(
            "SELECT status, error FROM ingest_log "
            "WHERE method = 'get_team' AND status = 'error'"
        ).fetchone()
    assert row is not None
    assert "boom" in row[1]

    # Data from the first run is still present.
    assert len(store.get_leagues(db=db)) == 1
    assert len(store.get_standings_for_league(47, SEASON, db=db)) == 2
    assert len(store.get_matches_for_league(47, SEASON, db=db)) == 1
    assert db_counts(db) == before
