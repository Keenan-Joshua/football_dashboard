"""Tests for PLAN task 15: dashboard app shell + data access."""

import sys
import uuid
from pathlib import Path

from streamlit.testing.v1 import AppTest

from fbd import store
from fbd.models import League, Match, MatchStatus, Standing

APP_PATH = Path(__file__).resolve().parent.parent / "app.py"
SEASON = "2026/2027"


def seed_db(tmp_path):
    """Create a temp DB with one league, one standing, and two matches."""
    db = tmp_path / "t.db"
    store.init_db(db)
    store.save_league(
        League(id=47, name="Premier League", country="England"), db=db
    )
    store.save_standing(
        Standing(
            league_id=47,
            season=SEASON,
            team_id=1,
            position=1,
            played=1,
            won=1,
            drawn=0,
            lost=0,
        ),
        db=db,
    )
    store.save_match(
        Match(
            id=1,
            league_id=47,
            season=SEASON,
            home_team_id=1,
            away_team_id=2,
            kickoff="2026-08-01T15:00:00Z",
        ),
        db=db,
    )
    store.save_match(
        Match(
            id=2,
            league_id=47,
            season=SEASON,
            home_team_id=1,
            away_team_id=2,
            status=MatchStatus.LIVE,
        ),
        db=db,
    )
    return db


def patch_dashboard(monkeypatch, db):
    """Point the dashboard at ``db`` with a unique cache version.

    The unique version keeps cached loaders from one test from being
    reused for another test's database.
    """
    import fbd.dashboard as dash

    monkeypatch.setattr(dash, "DB_PATH", str(db))
    monkeypatch.setattr(dash, "_CACHE_VERSION", f"v1-{uuid.uuid4().hex}")


def run_app(monkeypatch, tmp_path):
    db = seed_db(tmp_path)
    patch_dashboard(monkeypatch, db)
    at = AppTest.from_file(str(APP_PATH))
    at.run()
    return at


def find_selectbox(at, label):
    for sb in at.sidebar.selectbox:
        if sb.label == label:
            return sb
    raise AssertionError(f"no sidebar selectbox labeled {label!r}")


def test_dashboard_app_renders_shell(monkeypatch, tmp_path):
    at = run_app(monkeypatch, tmp_path)
    assert not at.exception

    # League selector with the seeded league id, season selector, and Refresh.
    league_box = find_selectbox(at, "League")
    assert league_box.value == 47
    assert "47" in league_box.options
    season_box = find_selectbox(at, "Season")
    assert season_box.options == [SEASON]
    assert any(b.label == "Refresh" for b in at.sidebar.button)

    # Main area shows the league name and basic counts.
    assert any(h.value == "Premier League" for h in at.main.subheader)
    assert any(m.label == "Standings rows" for m in at.main.metric)
    assert any(m.label == "Live matches" for m in at.main.metric)


def test_dashboard_app_empty_db_shows_info(monkeypatch, tmp_path):
    db = tmp_path / "t.db"
    store.init_db(db)
    patch_dashboard(monkeypatch, db)
    at = AppTest.from_file(str(APP_PATH))
    at.run()
    assert not at.exception
    assert not at.sidebar.selectbox
    assert any("No data yet" in info.value for info in at.main.info)


def test_get_seasons_returns_seeded_season(tmp_path):
    db = seed_db(tmp_path)
    assert store.get_seasons(db=db) == [SEASON]


def test_build_ingest_command():
    from fbd.dashboard import _build_ingest_command

    cmd = _build_ingest_command([47])
    assert cmd == [sys.executable, "-m", "fbd", "ingest", "--leagues", "47"]
    assert _build_ingest_command([]) == [sys.executable, "-m", "fbd", "ingest"]
