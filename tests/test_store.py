"""Tests for the SQLite schema + repository in fbd.store."""

import sqlite3

from fbd import store
from fbd.models import League, Match, MatchStatus, Player, PlayerStat, Standing, Team


def make_db(tmp_path, name="test.db"):
    db = tmp_path / name
    store.init_db(db)
    return db


def test_init_db_is_idempotent(tmp_path):
    db = make_db(tmp_path)
    store.init_db(db)  # second call must not raise
    with sqlite3.connect(db) as conn:
        names = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    assert {"leagues", "teams", "team_leagues", "players", "matches",
            "standings", "team_stats", "player_stats", "ingest_log"} <= names


def test_init_db_creates_missing_parent_dir(tmp_path):
    db = tmp_path / "data" / "nested" / "test.db"
    store.init_db(db)
    assert db.exists()
    with sqlite3.connect(db) as conn:
        names = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    assert {"leagues", "matches"} <= names


def test_init_db_accepts_bare_filename(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    store.init_db("bare.db")
    assert (tmp_path / "bare.db").exists()


def test_get_matches_for_league_upcoming_uses_parsed_kickoff(tmp_path):
    db = make_db(tmp_path)
    matches = [
        Match(id=1, league_id=47, season="2025/2026", home_team_id=1, away_team_id=2,
              kickoff="2000-01-01T15:00:00Z"),
        Match(id=2, league_id=47, season="2025/2026", home_team_id=1, away_team_id=2,
              kickoff="2099-01-01T15:00:00Z"),
        Match(id=3, league_id=47, season="2025/2026", home_team_id=1, away_team_id=2,
              kickoff=None),
        Match(id=4, league_id=47, season="2025/2026", home_team_id=1, away_team_id=2,
              kickoff="2099-01-01T15:00:00+00:00"),
        Match(id=5, league_id=47, season="2025/2026", home_team_id=1, away_team_id=2,
              kickoff="2000-01-01T15:00:00+00:00"),
    ]
    for m in matches:
        store.save_match(m, db=db)
    upcoming = store.get_matches_for_league(
        47, "2025/2026", upcoming=True, db=db
    )
    assert [m.id for m in upcoming] == [2, 3, 4]
    all_rows = store.get_matches_for_league(47, "2025/2026", db=db)
    assert [m.id for m in all_rows] == [1, 2, 3, 4, 5]


def test_save_and_get_leagues(tmp_path):
    db = make_db(tmp_path)
    store.save_league(League(id=47, name="Premier League", country="England"), db=db)
    leagues = store.get_leagues(db=db)
    assert len(leagues) == 1
    assert leagues[0].id == 47
    assert leagues[0].name == "Premier League"


def test_save_team_and_team_league(tmp_path):
    db = make_db(tmp_path)
    store.save_team(Team(id=1, name="Arsenal", short_name="ARS"), db=db)
    store.save_team_league(1, 47, db=db)
    with sqlite3.connect(db) as conn:
        rows = conn.execute(
            "SELECT team_id, league_id FROM team_leagues"
        ).fetchall()
    assert rows == [(1, 47)]


def test_save_match_roundtrip_and_queries(tmp_path):
    db = make_db(tmp_path)
    matches = [
        Match(
            id=1,
            league_id=47,
            season="2025/2026",
            home_team_id=1,
            away_team_id=2,
            kickoff="2000-01-01T15:00:00Z",
            status=MatchStatus.SCHEDULED,
        ),
        Match(
            id=2,
            league_id=47,
            season="2025/2026",
            home_team_id=3,
            away_team_id=4,
            kickoff="2099-01-01T15:00:00Z",
            status=MatchStatus.LIVE,
            home_score=1,
            away_score=1,
        ),
        Match(
            id=3,
            league_id=47,
            season="2025/2026",
            home_team_id=5,
            away_team_id=6,
        ),
    ]
    for m in matches:
        store.save_match(m, db=db)
    all_rows = store.get_matches_for_league(47, "2025/2026", db=db)
    assert [m.id for m in all_rows] == [1, 2, 3]
    upcoming = store.get_matches_for_league(
        47, "2025/2026", upcoming=True, db=db
    )
    assert [m.id for m in upcoming] == [2, 3]
    live = store.get_live_matches(db=db)
    assert [m.id for m in live] == [2]
    by_id = {m.id: m for m in all_rows}
    assert by_id[2].status is MatchStatus.LIVE
    assert (by_id[2].home_score, by_id[2].away_score) == (1, 1)


def test_save_match_idempotent(tmp_path):
    db = make_db(tmp_path)
    m = Match(id=1, league_id=47, season="2025/2026", home_team_id=1, away_team_id=2)
    store.save_match(m, db=db)
    store.save_match(m, db=db)
    with sqlite3.connect(db) as conn:
        count = conn.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
    assert count == 1


def test_save_and_get_standings(tmp_path):
    db = make_db(tmp_path)
    store.save_standing(
        Standing(
            league_id=47,
            season="2025/2026",
            team_id=1,
            position=1,
            played=5,
            won=3,
            drawn=1,
            lost=1,
            gf=10,
            ga=5,
            points=10,
            form=["W", "W", "D"],
        ),
        db=db,
    )
    rows = store.get_standings_for_league(47, "2025/2026", db=db)
    assert len(rows) == 1
    assert rows[0].team_id == 1
    assert rows[0].gd == 5
    assert rows[0].form == ["W", "W", "D"]
    # idempotent re-save
    store.save_standing(
        Standing(
            league_id=47,
            season="2025/2026",
            team_id=1,
            position=1,
            played=5,
            won=3,
            drawn=1,
            lost=1,
            gf=10,
            ga=5,
            points=10,
            form=["W", "W", "D"],
        ),
        db=db,
    )
    with sqlite3.connect(db) as conn:
        count = conn.execute("SELECT COUNT(*) FROM standings").fetchone()[0]
    assert count == 1


def test_save_and_get_team_stats(tmp_path):
    db = make_db(tmp_path)
    store.save_team_stat(
        team_id=1,
        league_id=47,
        season="2025/2026",
        raw={"data": [{"team_id": 1, "goals": 5}]},
        db=db,
    )
    items = store.get_team_stats(1, 47, "2025/2026", db=db)
    assert items == [{"team_id": 1, "goals": 5}]


def test_save_and_get_player_stats_top_scorers_top_assists(tmp_path):
    db = make_db(tmp_path)
    raw_payloads = [
        {"player_id": 10, "goals": 5},
        {"player_id": 11, "goals": 7},
        {"player_id": 12, "assists": 3},
        {"player_id": 20, "stats": {"goals": 2}},
    ]
    for item in raw_payloads:
        store.save_player_stat(
            player_id=item["player_id"],
            league_id=47,
            season="2025/2026",
            raw=[item],
            db=db,
        )
    items = store.get_player_stats(47, "2025/2026", db=db)
    assert len(items) == 4

    scorers = store.top_scorers(47, "2025/2026", db=db)
    assert [s.player_id for s in scorers] == [11, 10, 20]
    for stat in scorers:
        assert isinstance(stat, PlayerStat)
    top1 = store.top_scorers(47, "2025/2026", limit=1, db=db)
    assert [s.player_id for s in top1] == [11]
    assists = store.top_assists(47, "2025/2026", db=db)
    assert [s.player_id for s in assists] == [12]


def test_record_ingest_and_get_last_ingest(tmp_path):
    db = make_db(tmp_path)
    store.record_ingest(
        source="fotmob",
        method="get_league",
        started_at="2026-01-01T00:00:00+00:00",
        finished_at="2026-01-01T00:00:01+00:00",
        status="ok",
        records=1,
        db=db,
    )
    last = store.get_last_ingest(db=db)
    assert last is not None
    assert last["source"] == "fotmob"
    assert last["method"] == "get_league"
    assert last["records"] == 1
    assert last["error"] is None
    assert store.get_last_ingest(db=make_db(tmp_path, "empty.db")) is None


def test_repository_defaults_to_config_db_path(monkeypatch, tmp_path):
    db = make_db(tmp_path, "default.db")
    monkeypatch.setattr("fbd.config.DB_PATH", str(db))
    store.save_league(League(id=47, name="Premier League"), db=None)
    assert len(store.get_leagues(db=None)) == 1


def test_save_match_update_preserves_existing_season(tmp_path):
    db = make_db(tmp_path)
    store.save_match(
        Match(id=1, league_id=47, season="2025/2026", home_team_id=1, away_team_id=2),
        db=db,
    )
    store.save_match(
        Match(id=1, league_id=47, season=None, home_team_id=1, away_team_id=2),
        db=db,
    )
    with sqlite3.connect(db) as conn:
        row = conn.execute("SELECT season FROM matches WHERE id = 1").fetchone()
    assert row == ("2025/2026",)


def test_save_and_get_players(tmp_path):
    db = make_db(tmp_path)
    store.save_player(Player(id=1, name="Alpha"), db=db)
    store.save_player(Player(id=2, name="Beta", short_name="BTA"), db=db)
    players = store.get_players(db=db)
    assert [p.id for p in players] == [1, 2]
    assert players[0].name == "Alpha"
    assert players[1].name == "Beta"
    assert players[1].short_name == "BTA"


def test_get_seasons_filters_by_league(tmp_path):
    db = make_db(tmp_path)
    store.save_standing(
        Standing(
            league_id=47,
            season="2025/2026",
            team_id=1,
            position=1,
            played=1,
            won=1,
            drawn=0,
            lost=0,
        ),
        db=db,
    )
    store.save_standing(
        Standing(
            league_id=130,
            season="2025/2027",
            team_id=1,
            position=1,
            played=1,
            won=0,
            drawn=1,
            lost=0,
        ),
        db=db,
    )
    assert store.get_seasons(db=db) == ["2025/2027", "2025/2026"]
    assert store.get_seasons(db=db, league_id=47) == ["2025/2026"]
    assert store.get_seasons(db=db, league_id=130) == ["2025/2027"]
