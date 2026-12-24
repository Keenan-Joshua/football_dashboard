"""Tests for parse_league, parse_team, and current-season extraction."""

import json
from pathlib import Path

from fbd import normalize
from fbd.models import League, Team

FIXTURES = Path(__file__).parent / "fixtures"


def _load_fixture(name):
    with open(FIXTURES / name) as fh:
        return json.load(fh)


def test_parse_league_from_real_fixture():
    raw = _load_fixture("league_info.json")
    league = normalize.parse_league(raw)
    assert isinstance(league, League)
    assert league.id == 47
    assert league.name == "Premier League"
    assert league.country == "ENG"
    assert league.logo == (
        "https://images.fotmob.com/image_resources/logo/leaguelogo/47.png"
    )


def test_parse_league_with_id_kwarg():
    raw = _load_fixture("league_info.json")
    league = normalize.parse_league(raw, league_id=47)
    assert isinstance(league, League)
    assert league.id == 47
    assert league.name == "Premier League"


def test_parse_league_tolerates_bad_shapes():
    assert normalize.parse_league(None) is None
    assert normalize.parse_league("junk") is None
    assert normalize.parse_league({}) is None


def test_parse_team_from_synthetic_fixture():
    raw = _load_fixture("team.json")
    team = normalize.parse_team(raw)
    assert isinstance(team, Team)
    assert team.id == 9825
    assert team.name == "Arsenal"
    assert team.short_name == "Arsenal"
    assert team.country == "ENG"
    assert team.logo == (
        "https://images.fotmob.com/image_resources/teamlogo/9825.png"
    )


def test_parse_team_unwraps_details():
    raw = {
        "id": 9825,
        "name": "Arsenal",
        "details": {"id": 9825, "name": "Arsenal", "shortName": "ARS", "country": "ENG"},
    }
    team = normalize.parse_team(raw)
    assert isinstance(team, Team)
    assert (team.id, team.name, team.short_name, team.country) == (
        9825,
        "Arsenal",
        "ARS",
        "ENG",
    )
    assert team.logo == "https://images.fotmob.com/image_resources/teamlogo/9825.png"


def test_parse_team_tolerates_bad_shapes():
    assert normalize.parse_team(None) is None
    assert normalize.parse_team("junk") is None
    assert normalize.parse_team({}) is None


def test_parse_current_season_from_league_fixture():
    raw = _load_fixture("league_info.json")
    season = normalize.parse_current_season(raw)
    assert isinstance(season, str)
    assert season != ""
    assert season == "2026/2027"
