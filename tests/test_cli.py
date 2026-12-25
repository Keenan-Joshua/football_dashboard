"""Tests for the fbd CLI entry points."""

import contextlib
import json
from pathlib import Path

import pytest

from fbd import config, store
from fbd import ingest as ingest_mod
from fbd.cli import _parse_player_ids, main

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


def _load_fixture(name):
    with open(FIXTURES_DIR / name) as handle:
        return json.load(handle)


LEAGUE_RAW = _load_fixture("league_info.json")


class FakeClient:
    """Minimal stand-in for FotMobClient covering the fetchers used."""

    def __init__(self):
        self.get_league_queue = []
        self.teams = {}

    async def get_league(self, league_id, ccode3=None):
        return self.get_league_queue.pop(0)

    async def get_league_current_season(self, league_id):
        return SEASON

    async def get_team(self, team_id, ccode3=None):
        return self.teams[team_id]

    async def get_player(self, player_id):
        return {"data": {"id": player_id, "name": f"Player {player_id}"}}


def make_fake():
    fake = FakeClient()
    fake.get_league_queue = [LEAGUE_RAW, STANDINGS_RAW, FIXTURES_RAW]
    fake.teams = TEAMS
    return fake


def install_fake(monkeypatch, fake):
    @contextlib.asynccontextmanager
    async def cm():
        yield fake

    monkeypatch.setattr(ingest_mod, "create_fotmob_client", cm)


def test_help(capsys):
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])
    assert exc_info.value.code == 0
    out = capsys.readouterr().out
    assert "ingest" in out
    assert "list-leagues" in out


def test_list_leagues(capsys):
    main(["list-leagues"])
    out = capsys.readouterr().out
    assert "47" in out


def test_league_name_not_configured(monkeypatch, capsys):
    monkeypatch.setattr(config, "LEAGUE_NAME_TO_ID", {})
    with pytest.raises(SystemExit) as exc_info:
        main(["ingest", "--league-name", "La Liga", "--dry-run"])
    assert exc_info.value.code == 2
    err = capsys.readouterr().err
    assert "list-leagues" in err


def test_ingest_dry_run(monkeypatch, tmp_path):
    db = tmp_path / "cli.db"
    install_fake(monkeypatch, make_fake())
    main(["ingest", "--dry-run", "--db", str(db)])
    assert not db.exists()


def test_ingest_player_ids(monkeypatch, tmp_path):
    db = tmp_path / "cli.db"
    store.init_db(db)
    install_fake(monkeypatch, make_fake())
    main(["ingest", "--db", str(db), "--player-ids", "10,11"])
    players = store.get_players(db=db)
    assert len(players) == 2
    assert {player.id for player in players} == {10, 11}


def test_parse_player_ids():
    assert _parse_player_ids(None) == []
    assert _parse_player_ids("") == []
    assert _parse_player_ids("10,11") == [10, 11]
    assert _parse_player_ids(" 7 , 8 ") == [7, 8]
