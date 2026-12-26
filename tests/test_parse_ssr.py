"""Tests for parse_standings/parse_fixtures on the real SSR league payload."""

import json
from pathlib import Path

import pytest

from fbd import normalize
from fbd.models import Match, MatchStatus, Standing

FIXTURES = Path(__file__).parent / "fixtures"


def _load_fixture(name):
    with open(FIXTURES / name) as fh:
        return json.load(fh)


def test_parse_standings_from_ssr_league_payload():
    raw = _load_fixture("league_info.json")
    rows = normalize.parse_standings(raw)
    assert len(rows) == 20
    first = rows[0]
    assert isinstance(first, Standing)
    assert (first.team_id, first.position) == (9825, 1)
    assert (first.played, first.won, first.drawn, first.lost) == (16, 11, 4, 1)
    assert first.won == 11
    assert first.lost == 1
    assert first.points == 37
    assert first.league_id == 47
    assert first.season == "2026/2027"
    # every row carries the season from the payload details
    assert all(r.season == "2026/2027" for r in rows)


def test_parse_fixtures_from_ssr_league_payload():
    raw = _load_fixture("league_info.json")
    matches = normalize.parse_fixtures(raw)
    assert len(matches) == 380
    first = matches[0]
    assert isinstance(first, Match)
    assert first.id == 5795363
    assert (first.home_team_id, first.away_team_id) == (9825, 8669)
    assert first.kickoff == "2026-08-21T19:00:00Z"
    assert first.status is MatchStatus.FINISHED
    assert (first.home_score, first.away_score) == (3, 0)
    assert all(isinstance(m, Match) for m in matches)


def test_parse_standings_ssr_rows_without_context_raises():
    raw = {
        "table": [
            {
                "data": {
                    "table": {
                        "all": [
                            {
                                "id": 9825,
                                "idx": 1,
                                "played": 1,
                                "wins": 1,
                                "draws": 0,
                                "losses": 0,
                                "pts": 3,
                            }
                        ]
                    }
                }
            }
        ]
    }
    with pytest.raises(RuntimeError, match="league context"):
        normalize.parse_standings(raw)


def test_parse_fixtures_ssr_items_without_context_raises():
    raw = {"fixtures": {"allMatches": [{"id": 1, "home": {"id": 1}, "away": {"id": 2}}]}}
    with pytest.raises(RuntimeError, match="league context"):
        normalize.parse_fixtures(raw)


def test_parse_fixtures_unplayed_match_has_no_scores():
    raw = [
        {
            "id": 901,
            "league_id": 47,
            "season": "2025/2026",
            "home_team_id": 1,
            "away_team_id": 2,
        }
    ]
    matches = normalize.parse_fixtures(raw)
    assert len(matches) == 1
    m = matches[0]
    assert m.status is MatchStatus.SCHEDULED
    assert m.home_score is None
    assert m.away_score is None


def test_to_int_non_numeric_returns_none():
    from fbd.normalize import _to_int

    assert _to_int("Group A") is None
    assert _to_int(None) is None
    assert _to_int("3") == 3
