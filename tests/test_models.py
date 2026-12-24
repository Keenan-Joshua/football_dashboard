"""Tests for the fbd domain model dataclasses."""

from fbd.models import (
    League,
    Match,
    MatchStatus,
    PlayerStat,
    Standing,
    Team,
    TeamStat,
)


def test_match_defaults_status_scheduled():
    m = Match(id=1, league_id=47, season="2025/2026", home_team_id=1, away_team_id=2)
    assert m.status is MatchStatus.SCHEDULED
    assert m.kickoff is None
    assert m.home_score is None
    assert m.away_score is None
    assert m.competition is None
    assert m.round is None


def test_match_status_values():
    assert MatchStatus.SCHEDULED.value == "scheduled"
    assert MatchStatus.LIVE.value == "live"
    assert MatchStatus.FINISHED.value == "finished"


def test_match_with_full_values():
    m = Match(
        id=1,
        league_id=47,
        season="2025/2026",
        home_team_id=1,
        away_team_id=2,
        kickoff="2025-08-01T15:00:00Z",
        status=MatchStatus.LIVE,
        home_score=2,
        away_score=1,
        competition="Premier League",
        round=1,
    )
    assert m.status is MatchStatus.LIVE
    assert m.kickoff == "2025-08-01T15:00:00Z"
    assert (m.home_score, m.away_score) == (2, 1)
    assert m.competition == "Premier League"
    assert m.round == 1


def test_standing_gd_derived_from_gf_ga():
    s = Standing(
        league_id=47,
        season="2025/2026",
        team_id=1,
        position=1,
        played=2,
        won=1,
        drawn=0,
        lost=1,
        gf=3,
        ga=1,
    )
    assert s.gd == 2


def test_standing_explicit_gd_is_kept():
    s = Standing(
        league_id=47,
        season="2025/2026",
        team_id=1,
        position=1,
        played=2,
        won=1,
        drawn=0,
        lost=1,
        gf=3,
        ga=1,
        gd=9,
        form=["W", "L"],
    )
    assert s.gd == 9
    assert s.form == ["W", "L"]


def test_team_stat_raw_defaults_to_empty_dict():
    ts = TeamStat(team_id=1, league_id=47, season="2025/2026")
    assert ts.raw == {}


def test_player_stat_raw_defaults_to_empty_dict():
    ps = PlayerStat(player_id=2, league_id=47, season="2025/2026")
    assert ps.raw == {}


def test_league_and_team_instantiation():
    l = League(id=47, name="Premier League", country="England", logo="logo.png")
    t = Team(id=1, name="Arsenal", short_name="ARS", logo="ars.png", country="England")
    assert (l.id, l.name) == (47, "Premier League")
    assert (t.id, t.name, t.short_name) == (1, "Arsenal", "ARS")


def test_match_season_can_be_none():
    m = Match(id=1, league_id=47, season=None, home_team_id=1, away_team_id=2)
    assert m.season is None
