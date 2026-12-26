"""Regression tests for recent store/normalize/ingest fixes.

Offline by design: recorded fixtures and fake clients only.
"""

import pytest
from test_ingest import FakeClient, make_fake, run_ingest

from fbd import normalize, store
from fbd.ingest import (
    IngestOptions,
    _parse_today_item_league_id,
    _parse_today_league_map,
)
from fbd.models import Match


class BadSeasonClient(FakeClient):
    """FakeClient whose current-season endpoint returns junk."""

    async def get_league_current_season(self, league_id):
        return {}


# 1. init_db creates missing parent dirs


def test_init_db_creates_missing_parent_dirs(tmp_path):
    db = tmp_path / "sub" / "t.db"
    store.init_db(db)  # must not raise even though the parent is missing
    assert db.exists()


# 2. get_matches_for_league(upcoming=True) filters by real time


def seed_matches(db):
    matches = [
        Match(
            id=1,
            league_id=47,
            season="2026/2027",
            home_team_id=1,
            away_team_id=2,
            kickoff="2999-01-01T00:00:00Z",
        ),
        Match(
            id=2,
            league_id=47,
            season="2026/2027",
            home_team_id=1,
            away_team_id=2,
            kickoff="2020-01-01T00:00:00Z",
        ),
        Match(
            id=3,
            league_id=47,
            season="2026/2027",
            home_team_id=1,
            away_team_id=2,
            kickoff=None,
        ),
    ]
    for match in matches:
        store.save_match(match, db=db)
    return matches


def test_get_matches_for_league_upcoming_filters_by_real_time(tmp_path):
    db = tmp_path / "t.db"
    store.init_db(db)
    seed_matches(db)
    # Control: without the flag all three matches are returned.
    all_rows = store.get_matches_for_league(47, "2026/2027", db=db)
    assert [m.id for m in all_rows] == [1, 2, 3]
    # upcoming=True keeps the future kickoff and the kickoff-less match.
    upcoming = store.get_matches_for_league(
        47, "2026/2027", upcoming=True, db=db
    )
    assert [m.id for m in upcoming] == [1, 3]


# 3. parse_search_player skips junk


def test_parse_search_player_skips_junk():
    raw = ["junk", 42, {"type": "player", "id": 1}, {"type": "team", "id": 2}]
    assert normalize.parse_search_player(raw) == [{"type": "player", "id": 1}]


# 4/5. SSR payload with rows/items but no league context


def test_parse_standings_ssr_rows_without_context_raises():
    payload = {"table": [{"data": {"table": {"all": [{"id": 1}]}}}]}
    with pytest.raises(RuntimeError, match="league context"):
        normalize.parse_standings(payload)


def test_parse_fixtures_ssr_items_without_context_raises():
    payload = {
        "fixtures": {"allMatches": [{"id": 1, "home": {"id": 1}, "away": {"id": 2}}]}
    }
    with pytest.raises(RuntimeError, match="league context"):
        normalize.parse_fixtures(payload)


# 6. step_current_season with an unparseable season is an isolated error


def test_step_current_season_unparseable_season_isolated(monkeypatch, tmp_path):
    db = tmp_path / "t.db"
    store.init_db(db)
    options = IngestOptions(db=str(db))
    fake = make_fake()
    fake.__class__ = BadSeasonClient
    result = run_ingest(monkeypatch, fake, options)
    assert len(result.errors) == 1
    assert result.errors[0].method == "get_league_current_season"
    assert result.errors[0].league_id == 47
    # Other steps still ran.
    assert result.counts["get_league"] == 1
    assert result.counts["standings"] == 2


# 7. step_players gating: player stats need --include-stats


def test_step_players_gating(monkeypatch, tmp_path):
    db = tmp_path / "t.db"
    store.init_db(db)
    options = IngestOptions(db=str(db), player_ids=[10])
    result = run_ingest(monkeypatch, make_fake(), options)
    # Player details are fetched for player_ids, but player stats are not.
    assert result.counts.get("get_player") == 1
    assert "player_stats" not in result.counts


# 8. _parse_today_item_league_id ignores unresolvable refs


def test_parse_today_item_league_id_unresolvable_ref():
    payload = {
        "matches": [{"id": 9001, "matchDayLeague": {"id": 9999}}],
        "MatchDayLeague": [{"id": 999, "primaryId": 47}],
    }
    league_map = _parse_today_league_map(payload)
    assert league_map == {999: 47}
    item = {"id": 9001, "matchDayLeague": {"id": 9999}}
    assert _parse_today_item_league_id(item, league_map) is None
    # An item without its own reference still resolves via the
    # single-day-league fallback.
    plain_item = {"id": 9001}
    assert _parse_today_item_league_id(plain_item, league_map) == 47
