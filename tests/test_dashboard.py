"""Tests for PLAN task 15: dashboard app shell + data access."""

import json
import sys
import uuid
from pathlib import Path

from streamlit.testing.v1 import AppTest

from fbd import store
from fbd.models import League, Match, MatchStatus, Player, Standing, Team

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
    store.save_team(Team(id=1, name="Alpha", short_name="ALP"), db=db)
    store.save_team_league(1, 47, db=db)
    store.save_team_stat(
        team_id=1,
        league_id=47,
        season=SEASON,
        raw={"id": 1, "name": "Alpha"},
        db=db,
    )
    # Player from the captured get_player payload.
    with open(Path(__file__).parent / "fixtures" / "player.json") as fh:
        player_payload = json.load(fh)
    player_data = player_payload["data"]
    store.save_player(
        Player(id=player_data["id"], name=player_data["name"]), db=db
    )
    # Player stats: one scorer (Viktor, 7 goals), one more (id 10, 5 goals),
    # one assist (id 12, 3 assists).
    store.save_player_stat(
        player_id=player_data["id"],
        league_id=47,
        season=SEASON,
        raw=[{"player_id": player_data["id"], "goals": 7}],
        db=db,
    )
    store.save_player_stat(
        player_id=10,
        league_id=47,
        season=SEASON,
        raw=[{"player_id": 10, "goals": 5}],
        db=db,
    )
    store.save_player_stat(
        player_id=12,
        league_id=47,
        season=SEASON,
        raw=[{"player_id": 12, "assists": 3}],
        db=db,
    )
    # Team for search matching.
    store.save_team(Team(id=99, name="Search United"), db=db)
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

    # League selector (option labels show names), season selector, and Refresh.
    league_box = find_selectbox(at, "League")
    assert league_box.value == 47
    assert "Premier League" in league_box.options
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
    # The Refresh button is still rendered for an empty database.
    assert any(b.label == "Refresh" for b in at.sidebar.button)


def test_get_seasons_returns_seeded_season(tmp_path):
    db = seed_db(tmp_path)
    assert store.get_seasons(db=db) == [SEASON]


def test_build_ingest_command():
    from fbd.dashboard import _build_ingest_command

    cmd = _build_ingest_command([47])
    assert cmd == [sys.executable, "-m", "fbd", "ingest", "--leagues", "47"]
    assert _build_ingest_command([]) == [sys.executable, "-m", "fbd", "ingest"]


def test_dashboard_overview_and_standings_tabs(monkeypatch, tmp_path):
    at = run_app(monkeypatch, tmp_path)
    assert not at.exception

    # Standings tab: dataframe contains the seeded standing row.
    assert at.main.dataframe, "expected a dataframe in the Standings tab"
    df = at.main.dataframe[0].value
    records = df.to_dict("records")
    row = [r for r in records if r["position"] == 1]
    assert row
    assert row[0]["team"] == "Alpha"
    assert row[0]["played"] == 1
    assert row[0]["won"] == 1

    # Overview: live match line is rendered; the past-kickoff fixture's
    # kickoff string must not appear (it is not upcoming).
    values = [m.value for m in at.main.markdown]
    assert any("Live match: Alpha vs 2" in v for v in values)
    assert not any("2026-08-01T15:00:00Z" in v for v in values)


def test_dashboard_standings_tab_empty_selection(monkeypatch, tmp_path):
    db = tmp_path / "t.db"
    store.init_db(db)
    store.save_league(League(id=47, name="Premier League"), db=db)
    patch_dashboard(monkeypatch, db)
    at = AppTest.from_file(str(APP_PATH))
    at.run()
    assert not at.exception
    assert any(
        "No standings for the selection." in info.value for info in at.main.info
    )


def test_get_teams_for_league_seed(tmp_path):
    db = seed_db(tmp_path)
    teams = store.get_teams_for_league(47, db=db)
    assert [t.id for t in teams] == [1]
    assert teams[0].name == "Alpha"


def test_dashboard_team_selectbox(monkeypatch, tmp_path):
    at = run_app(monkeypatch, tmp_path)
    assert not at.exception

    # Team selector fed from the DB (only team 1 is linked to league 47).
    team_box = find_selectbox(at, "Team")
    assert team_box.options == ["Alpha"]


def test_dashboard_fixtures_tab(monkeypatch, tmp_path):
    at = run_app(monkeypatch, tmp_path)
    assert not at.exception

    # Tabs include the new pages.
    tab_labels = [tab.label for tab in at.main.tabs]
    assert "Fixtures/Results" in tab_labels
    assert "Team stats" in tab_labels

    # Date filter selectbox with "All" as the default choice.
    date_boxes = [sb for sb in at.main.selectbox if sb.label == "Date"]
    assert date_boxes
    assert "All" in date_boxes[0].options

    values = [m.value for m in at.main.markdown]
    assert any("Alpha vs 2" in v for v in values)
    assert not any("FT" in v for v in values)
    sched_lines = [v for v in values if "[Scheduled]" in v]
    assert sched_lines
    for v in sched_lines:
        assert "FT" not in v
        assert "LIVE" not in v
    assert any("[LIVE]" in v for v in values)


def test_dashboard_team_stats_tab(monkeypatch, tmp_path):
    at = run_app(monkeypatch, tmp_path)
    assert not at.exception

    # A dataframe exists (Standings plus Team stats); find the one
    # whose records contain the seeded raw stat dict.
    found = False
    for df_el in at.main.dataframe:
        records = df_el.value.to_dict("records")
        if any(r.get("name") == "Alpha" for r in records):
            found = True
    assert found


def test_dashboard_team_stats_tab_no_team(monkeypatch, tmp_path):
    db = tmp_path / "t.db"
    store.init_db(db)
    store.save_league(League(id=47, name="Premier League"), db=db)
    patch_dashboard(monkeypatch, db)
    at = AppTest.from_file(str(APP_PATH))
    at.run()
    assert not at.exception
    assert not any(sb.label == "Team" for sb in at.sidebar.selectbox)
    assert any("Select a team." in info.value for info in at.main.info)


def test_dashboard_fixtures_tab_no_matches(monkeypatch, tmp_path):
    db = tmp_path / "t.db"
    store.init_db(db)
    store.save_league(League(id=47, name="Premier League"), db=db)
    patch_dashboard(monkeypatch, db)
    at = AppTest.from_file(str(APP_PATH))
    at.run()
    assert not at.exception
    assert any(
        "No fixtures for the selection." in info.value for info in at.main.info
    )


def _dataframe_rows(df_el):
    """Extract (label, value) pairs from a dataframe element.

    Dataframe elements render list rows as [label, value], which pandas
    turns into records keyed by the integer column labels 0 and 1.
    Dict rows (e.g. the standings table) are skipped.
    """
    records = df_el.value.to_dict("records")
    rows = []
    for rec in records:
        if isinstance(rec, dict) and 0 in rec and 1 in rec:
            rows.append((rec[0], rec[1]))
    return rows


def test_dashboard_player_stats_tab(monkeypatch, tmp_path):
    at = run_app(monkeypatch, tmp_path)
    assert not at.exception

    rows = []
    for df_el in at.main.dataframe:
        rows.extend(_dataframe_rows(df_el))
    # Top scorers: Viktor Gyökeres with 7 goals, plus id 10 with 5.
    assert ("Viktor Gyökeres", 7) in rows
    assert ("Player 10", 5) in rows
    # Top assists: Player 12 with 3 assists.
    assert ("Player 12", 3) in rows


def test_dashboard_search_tab(monkeypatch, tmp_path):
    at = run_app(monkeypatch, tmp_path)
    assert not at.exception
    assert at.main.text_input, "expected a search text_input"

    for term, expected in (
        ("Viktor", "- Player: Viktor Gyökeres"),
        ("Premier", "- League: Premier League"),
        ("Search", "- Team: Search United"),
    ):
        at.main.text_input[0].set_value(term)
        at.run()
        assert not at.exception
        values = [m.value for m in at.main.markdown]
        assert expected in values


def test_dashboard_search_no_term(monkeypatch, tmp_path):
    at = run_app(monkeypatch, tmp_path)
    assert not at.exception
    assert any(
        "Enter a search term." in info.value for info in at.main.info
    )


def test_dashboard_search_no_matches(monkeypatch, tmp_path):
    at = run_app(monkeypatch, tmp_path)
    assert not at.exception
    at.main.text_input[0].set_value("zzzz")
    at.run()
    assert not at.exception
    assert any(
        "No matches for 'zzzz'." in info.value for info in at.main.info
    )
