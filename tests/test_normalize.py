"""Tests for the tolerant parse_* functions in fbd.normalize."""

import asyncio

from fbd import fetchers, normalize
from fbd.models import Match, MatchStatus, Standing


def test_parse_standings_empty_data():
    assert normalize.parse_standings({"data": []}) == []


def test_parse_standings_missing_required_keys_skipped():
    raw = {"data": [{"season": "2025/2026", "team_id": 1, "position": 1}]}
    assert normalize.parse_standings(raw) == []


def test_parse_standings_maps_rows_and_derives_gd():
    raw = {
        "data": [
            {
                "league_id": 47,
                "season": "2025/2026",
                "team_id": 1,
                "position": 1,
                "played": 5,
                "won": 3,
                "drawn": 1,
                "lost": 1,
                "gf": 10,
                "ga": 5,
                "points": 10,
                "form": ["W", "W", "D"],
            },
            {
                "league_id": 47,
                "season": "2025/2026",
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
    }
    rows = normalize.parse_standings(raw)
    assert len(rows) == 2
    first, second = rows
    assert isinstance(first, Standing)
    assert (first.league_id, first.season, first.team_id, first.position) == (47, "2025/2026", 1, 1)
    assert (first.played, first.won, first.drawn, first.lost) == (5, 3, 1, 1)
    assert (first.gf, first.ga, first.gd) == (10, 5, 5)
    assert (first.points, first.form) == (10, ["W", "W", "D"])
    assert second.form is None
    assert second.gd == 4


def test_parse_standings_tolerates_bad_shapes():
    assert normalize.parse_standings(None) == []
    assert normalize.parse_standings("nope") == []
    assert normalize.parse_standings({"data": "not-a-list"}) == []
    assert normalize.parse_standings([{"id": 1}, "junk", None]) == []


def test_parse_fixtures_maps_matches():
    raw = [
        {
            "id": 900,
            "league_id": 47,
            "season": "2025/2026",
            "home_team_id": 1,
            "away_team_id": 2,
            "kickoff": "2025-08-01T15:00:00Z",
            "status": "live",
            "homeScore": 2,
            "awayScore": 1,
            "competition": "Premier League",
            "round": 1,
        },
        {"id": 901, "league_id": 47, "season": "2025/2026", "home_team_id": 1},
    ]
    matches = normalize.parse_fixtures(raw)
    assert len(matches) == 1
    m = matches[0]
    assert isinstance(m, Match)
    assert (m.id, m.league_id, m.season, m.home_team_id, m.away_team_id) == (900, 47, "2025/2026", 1, 2)
    assert m.status is MatchStatus.LIVE
    assert (m.home_score, m.away_score) == (2, 1)
    assert (m.kickoff, m.competition, m.round) == (
        "2025-08-01T15:00:00Z",
        "Premier League",
        1,
    )


def test_parse_fixtures_tolerates_status_dicts_and_bad_items():
    raw = [
        {"id": 2, "league_id": 47, "season": "s", "home_team_id": 1, "away_team_id": 2,
         "status": {"finished": True}, "utcTime": "2025-01-01T00:00:00Z"},
        "junk",
        {"id": 3, "season": "s"},
    ]
    matches = normalize.parse_fixtures(raw)
    assert len(matches) == 1
    assert matches[0].status is MatchStatus.FINISHED
    assert matches[0].kickoff == "2025-01-01T00:00:00Z"
    assert matches[0].home_score is None


def test_parse_fixtures_wraps_payload_dicts():
    raw = {"matches": [{"id": 5, "league_id": 47, "season": "s",
                        "home_team_id": 1, "away_team_id": 2}]}
    matches = normalize.parse_fixtures(raw)
    assert len(matches) == 1
    assert matches[0].id == 5


def test_parse_team_fixtures_is_tolerant():
    assert normalize.parse_team_fixtures(None) == []
    assert normalize.parse_team_fixtures({"data": "nope"}) == []
    matches = normalize.parse_team_fixtures(
        [{"id": 7, "league_id": 47, "season": "s", "home_team_id": 1, "away_team_id": 2}]
    )
    assert len(matches) == 1


def test_parse_current_season_variants():
    assert normalize.parse_current_season({}) == ""
    assert normalize.parse_current_season(None) == ""
    assert normalize.parse_current_season({"season": "2025/2026"}) == "2025/2026"
    assert normalize.parse_current_season({"table": {"data": {"selectedSeason": "2024/2025"}}}) == "2024/2025"
    assert normalize.parse_current_season({"allAvailableSeasons": []}) == ""


def test_parse_team_stats_and_player_stats():
    raw = {"data": [{"teamId": 7, "leagueId": 47, "season": "2025/2026"}, {"foo": 1}]}
    stats = normalize.parse_team_stats(raw)
    assert len(stats) == 1
    assert (stats[0].team_id, stats[0].league_id, stats[0].season) == (7, 47, "2025/2026")
    assert stats[0].raw == {"teamId": 7, "leagueId": 47, "season": "2025/2026"}

    raw_ps = [{"player_id": 5, "league_id": 47, "season": "2025/2026"}]
    ps = normalize.parse_player_stats(raw_ps)
    assert len(ps) == 1
    assert (ps[0].player_id, ps[0].league_id, ps[0].season) == (5, 47, "2025/2026")

    assert normalize.parse_team_stats(None) == []
    assert normalize.parse_player_stats("junk") == []


def test_parse_search_player():
    raw = [{"type": "player", "id": 1}, {"type": "team", "id": 2}, {"term": "x"}]
    assert normalize.parse_search_player(raw) == [{"type": "player", "id": 1}, {"term": "x"}]
    assert normalize.parse_search_player({}) == []
    assert normalize.parse_search_player(None) == []


def test_fetchers_wrap_client_and_parse():
    class FakeClient:
        async def get_league(self, league_id, ccode3=None):
            return {"league_id": league_id}

        async def standings(self, league_id):
            return {"data": [{"league_id": league_id, "season": "2025/2026",
                              "team_id": 1, "position": 1}]}

        async def get_league_fixtures(self, league_id, season):
            return [{"id": 1, "league_id": league_id, "season": season,
                     "home_team_id": 1, "away_team_id": 2}]

        async def get_league_current_season(self, league_id):
            return {"table": {"data": {"selectedSeason": "2025/2026"}}}

        async def get_team(self, team_id, ccode3=None):
            return {"team_id": team_id}

        async def get_team_fixtures(self, team_id):
            return [{"id": 9, "league_id": 47, "season": "s",
                     "home_team_id": 1, "away_team_id": 2}]

        async def get_team_stats(self, team_id, tournament_id, is_team_sub_tab=False):
            return {"data": [{"teamId": team_id, "leagueId": tournament_id,
                              "season": "2025/2026"}]}

        async def player_stats(self, player_id, season_id="0-1", is_first_season=False):
            return [{"player_id": player_id, "league_id": 47, "season": season_id}]

        async def search_player(self, term, hits=50):
            return [{"type": "player", "term": term}]

        async def get_player(self, player_id):
            return {"player_id": player_id}

        async def todays_games(self):
            return {"leagues": []}

        async def get_matches_by_date(self, date):
            return {"date": date}

    async def run():
        client = FakeClient()
        league = await fetchers.get_league(client, 47, ccode3="GBR")
        assert league == {"league_id": 47}
        rows = await fetchers.standings(client, 47)
        assert len(rows) == 1 and isinstance(rows[0], Standing)
        matches = await fetchers.get_league_fixtures(client, 47, "2025/2026")
        assert len(matches) == 1
        assert await fetchers.get_league_current_season(client, 47) == "2025/2026"
        team = await fetchers.get_team(client, 1, ccode3="GBR")
        assert team == {"team_id": 1}
        team_matches = await fetchers.get_team_fixtures(client, 1)
        assert len(team_matches) == 1
        stats = await fetchers.get_team_stats(client, 1, 999, is_team_sub_tab=True)
        assert len(stats) == 1
        player_rows = await fetchers.player_stats(client, 5, season_id="2025/2026")
        assert len(player_rows) == 1
        suggestions = await fetchers.search_player(client, "messi", hits=5)
        assert suggestions == [{"type": "player", "term": "messi"}]
        player = await fetchers.get_player(client, 5)
        assert player == {"player_id": 5}
        today = await fetchers.todays_games(client)
        assert today == {"leagues": []}
        by_date = await fetchers.get_matches_by_date(client, "20251222")
        assert by_date == {"date": "20251222"}

    asyncio.run(run())
