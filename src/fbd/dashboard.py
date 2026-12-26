"""Streamlit dashboard shell: selectors plus read-only data access.

All data access goes through the store helpers in :mod:`fbd.store`.
The cached loaders below are decorated with ``@st.cache_data`` and take
a ``version`` argument that is part of the cache key. After a
successful refresh the version is bumped (see
:func:`_bump_cache_version`) so the next run re-reads the database.
The dashboard is read-only; ingestion happens via a subprocess
(``python -m fbd ingest``) triggered by the Refresh button.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import streamlit as st

from . import config, store
from .models import League, Match, MatchStatus, Player, PlayerStat, Standing, Team

# Database path used by the cached loaders. Kept at module level so it
# can be swapped (e.g. in tests).
DB_PATH = config.DB_PATH

# Cache-busting version, bumped after a successful refresh.
_CACHE_VERSION = "v1"

# Cache TTL for the cached loaders.
_CACHE_TTL = 3600

# Maximum number of upcoming fixtures shown in the Overview tab.
_MAX_UPCOMING_FIXTURES = 5


def _bump_cache_version() -> None:
    """Bump the cache-busting version."""
    global _CACHE_VERSION
    _CACHE_VERSION += "-refresh"


@st.cache_data(ttl=_CACHE_TTL)
def get_leagues(version: str) -> list[League]:
    """Return all leagues for the configured database."""
    return store.get_leagues(db=DB_PATH)


@st.cache_data(ttl=_CACHE_TTL)
def get_seasons(version: str, league_id: int | None = None) -> list[str]:
    """Return the distinct season labels, optionally for one league."""
    return store.get_seasons(db=DB_PATH, league_id=league_id)


@st.cache_data(ttl=_CACHE_TTL)
def get_standings(version: str, league_id: int, season: str) -> list[Standing]:
    """Return the standings rows for one league and season."""
    return store.get_standings_for_league(league_id, season, db=DB_PATH)


@st.cache_data(ttl=_CACHE_TTL)
def get_matches(version: str, league_id: int, season: str) -> list[Match]:
    """Return the matches for one league and season."""
    return store.get_matches_for_league(league_id, season, db=DB_PATH)


@st.cache_data(ttl=_CACHE_TTL)
def get_teams(version: str, league_id: int) -> list[Team]:
    """Return the teams linked to one league."""
    return store.get_teams_for_league(league_id, db=DB_PATH)


@st.cache_data(ttl=_CACHE_TTL)
def get_team_stats(version: str, team_id: int, league_id: int, season: str) -> list[dict]:
    """Return the raw stat payloads for one team in one season."""
    return store.get_team_stats(team_id, league_id, season, db=DB_PATH)


@st.cache_data(ttl=_CACHE_TTL)
def get_live_matches(version: str) -> list[Match]:
    """Return all live matches."""
    return store.get_live_matches(db=DB_PATH)


@st.cache_data(ttl=_CACHE_TTL)
def get_last_ingest(version: str) -> dict | None:
    """Return the most recent ingest log row, or None."""
    return store.get_last_ingest(db=DB_PATH)


@st.cache_data(ttl=_CACHE_TTL)
def get_players(version: str) -> list[Player]:
    """Return all players."""
    return store.get_players(db=DB_PATH)


@st.cache_data(ttl=_CACHE_TTL)
def get_all_teams(version: str) -> list[Team]:
    """Return all teams."""
    return store.get_all_teams(db=DB_PATH)


@st.cache_data(ttl=_CACHE_TTL)
def get_top_scorers(version: str, league_id: int, season: str) -> list[PlayerStat]:
    """Return the top scorers for a league and season."""
    return store.top_scorers(league_id, season, db=DB_PATH)


@st.cache_data(ttl=_CACHE_TTL)
def get_top_assists(version: str, league_id: int, season: str) -> list[PlayerStat]:
    """Return the top assistants for a league and season."""
    return store.top_assists(league_id, season, db=DB_PATH)


def _is_upcoming(kickoff: str | None) -> bool:
    """Return True if ``kickoff`` is missing or in the future."""
    if kickoff is None:
        return True
    try:
        parsed = datetime.fromisoformat(kickoff)
    except ValueError:
        return False
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed >= datetime.now(UTC)


def _format_team_pair(match: Match, team_names: dict[int, str] | None = None) -> str:
    """Return a simple 'home vs away' label for a match.

    Team ids are resolved through ``team_names`` when available;
    unknown ids fall back to the id itself.
    """

    def label(team_id: int) -> str:
        if team_names is not None:
            return str(team_names.get(team_id, team_id))
        return str(team_id)

    return f"{label(match.home_team_id)} vs {label(match.away_team_id)}"


def _status_badge(status: MatchStatus) -> str:
    """Return the display badge for a match status."""
    if status is MatchStatus.FINISHED:
        return "FT"
    if status is MatchStatus.LIVE:
        return "LIVE"
    return "Scheduled"


def _render_overview_tab(
    league: League | None,
    matches: Sequence[Match],
    live: Sequence[Match],
    last_ingest: dict | None,
    team_names: dict[int, str],
) -> None:
    """Render the Overview tab: league card, next fixtures, live matches."""
    league_name = league.name if league is not None else "Selected league"
    st.markdown(f"**League: {league_name}**")
    if league is not None and league.country:
        st.caption(f"Country: {league.country}")

    upcoming = [match for match in matches if _is_upcoming(match.kickoff)]
    upcoming = upcoming[:_MAX_UPCOMING_FIXTURES]
    if upcoming:
        for match in upcoming:
            kickoff = f" (kickoff: {match.kickoff})" if match.kickoff else ""
            st.markdown(f"- Fixture: {_format_team_pair(match, team_names)}{kickoff}")
    else:
        st.info("No upcoming fixtures.")

    if live:
        for match in live:
            if match.home_score is None or match.away_score is None:
                score = "no score"
            else:
                score = f"{match.home_score}-{match.away_score}"
            st.markdown(f"- Live match: {_format_team_pair(match, team_names)} ({score})")
    else:
        st.info("No live matches.")

    if last_ingest is not None:
        st.caption(f"Last ingest: {last_ingest.get('finished_at')}")


def _render_standings_tab(
    standings: Sequence[Standing],
    team_names: dict[int, str],
) -> None:
    """Render the Standings tab as a table of the selection's rows."""
    if not standings:
        st.info("No standings for the selection.")
        return
    rows: list[dict[str, object]] = []
    for standing in standings:
        form = ",".join(standing.form) if standing.form else "None"
        rows.append(
            {
                "position": standing.position,
                "team": team_names.get(standing.team_id, standing.team_id),
                "played": standing.played,
                "won": standing.won,
                "drawn": standing.drawn,
                "lost": standing.lost,
                "gf": standing.gf,
                "ga": standing.ga,
                "gd": standing.gd,
                "points": standing.points,
                "form": form,
            }
        )
    st.dataframe(rows)


def _render_fixtures_tab(
    matches: Sequence[Match],
    team_names: dict[int, str],
) -> None:
    """Render the Fixtures/Results tab: date filter plus fixture lines."""
    dates = sorted({match.kickoff[:10] for match in matches if match.kickoff})
    date_choice = st.selectbox("Date", options=["All"] + dates)
    visible = [
        match
        for match in matches
        if date_choice == "All"
        or (match.kickoff is not None and match.kickoff.startswith(date_choice))
    ]
    if not visible:
        st.info("No fixtures for the selection.")
        return
    for match in visible:
        pair = _format_team_pair(match, team_names)
        if match.home_score is not None and match.away_score is not None:
            score = f"{match.home_score}-{match.away_score}"
        else:
            score = "no score"
        badge = _status_badge(match.status)
        st.markdown(f"- Fixture: {pair} (score: {score}) [{badge}]")


def _render_team_stats_tab(
    team_id: int | None,
    league_id: int | None,
    season: str | None,
    version: str,
) -> None:
    """Render the Team stats tab for the selected team, league, and season."""
    if team_id is None:
        st.info("Select a team.")
        return
    if season is None:
        st.info("Select a season to view team stats.")
        return
    if league_id is None:
        st.info("Select a league to view team stats.")
        return
    stats = get_team_stats(version, team_id, league_id, season)
    if not stats:
        st.info("No team stats for the selection.")
        return
    st.dataframe(list(stats))


# Metric keys (in order) used to read goal/assist counts from raw
# player-stat payload items.
_TOP_SCORER_KEYS = (
    "goals",
    "goalsScored",
    "totalGoals",
    "goalCount",
    "goalsCount",
    "scored",
)
_TOP_ASSIST_KEYS = ("assists", "assisted", "totalAssists", "assistsCount")


def _stat_metric_value(item: dict[str, Any], keys: tuple[str, ...]) -> Any:
    """Return the first present metric value from ``item``."""
    for key in keys:
        if key in item and item[key] is not None:
            return item[key]
    return None


def _player_label(player_id: int, name_map: dict[int, str]) -> str:
    """Return the display name for a player id."""
    return name_map.get(player_id) or f"Player {player_id}"


def _player_stats_rows(
    stats: Sequence[PlayerStat],
    players: Sequence[Player],
    keys: tuple[str, ...],
) -> list[list[Any]]:
    """Build [label, metric] rows for the given player stats."""
    name_map = {player.id: player.name for player in players}
    rows: list[list[Any]] = []
    for stat in stats:
        item = stat.raw if isinstance(stat.raw, dict) else {}
        value = _stat_metric_value(item, keys)
        rows.append([_player_label(stat.player_id, name_map), value])
    return rows


def _render_player_stats_tab(
    top_scorers: Sequence[PlayerStat],
    top_assists: Sequence[PlayerStat],
    players: Sequence[Player],
) -> None:
    """Render the Player stats tab: top scorers and top assistants."""
    if not top_scorers:
        st.info("No top scorers for the selection.")
    else:
        st.dataframe(_player_stats_rows(top_scorers, players, _TOP_SCORER_KEYS))
    if not top_assists:
        st.info("No top assists for the selection.")
    else:
        st.dataframe(_player_stats_rows(top_assists, players, _TOP_ASSIST_KEYS))


def _render_search_tab(
    players: Sequence[Player],
    teams: Sequence[Team],
    leagues: Sequence[League],
    term: str | None = None,
) -> None:
    """Render the Search tab: filter DB rows by a free-text term."""
    if term is None:
        term = st.text_input("Search", value="")
    if term is None or not term.strip():
        st.info("Enter a search term.")
        return
    term_cf = term.casefold()
    matches: list[str] = []
    for league in leagues:
        if term_cf in league.name.casefold():
            matches.append(f"- League: {league.name}")
    for team in teams:
        if term_cf in team.name.casefold() or (
            team.short_name and term_cf in team.short_name.casefold()
        ):
            matches.append(f"- Team: {team.name}")
    for player in players:
        if term_cf in player.name.casefold() or term.strip() in str(player.id):
            matches.append(f"- Player: {player.name}")
    if not matches:
        st.info(f"No matches for {term!r}.")
        return
    for line in matches:
        st.markdown(line)


def _build_ingest_command(
    league_ids: Sequence[int],
    db_path: str | None = None,
) -> list[str]:
    """Build the subprocess command for the ingest entry point."""
    cmd = [sys.executable, "-m", "fbd", "ingest"]
    if league_ids:
        cmd += ["--leagues", ",".join(str(i) for i in league_ids)]
    if db_path is not None and db_path != config.DB_PATH:
        cmd += ["--db", db_path]
    return cmd


def _handle_refresh(league_ids: Sequence[int]) -> None:
    """Run the ingest subprocess for ``league_ids`` and refresh the UI."""
    cmd = _build_ingest_command(league_ids, db_path=DB_PATH)
    with st.spinner("Refreshing from FotMob..."):
        result = subprocess.run(
            cmd, check=False, capture_output=True, text=True
        )
    if result.returncode == 0:
        _bump_cache_version()
        st.toast("Ingest complete")
        st.rerun()
    else:
        st.error("Ingest failed:\n" + (result.stderr or result.stdout)[-800:])


def main() -> None:
    """Render the dashboard shell."""
    store.init_db(DB_PATH)          # idempotent; creates data/ + tables if missing
    leagues = get_leagues(_CACHE_VERSION)
    if not leagues:
        st.info("No data yet — run Refresh.")

    # Players and teams are loaded globally (for the Search tab).
    players = get_players(_CACHE_VERSION)
    all_teams = get_all_teams(_CACHE_VERSION)
    team_names = {t.id: t.name for t in all_teams}

    league_id: int | None = None
    if leagues:
        league_names = {league.id: league.name for league in leagues}
        league_id = st.sidebar.selectbox(
            "League",
            options=[league.id for league in leagues],
            format_func=lambda i: league_names.get(i, str(i)),
        )
    seasons = get_seasons(_CACHE_VERSION, league_id)
    season: str | None = None
    if seasons:
        season = st.sidebar.selectbox("Season", options=seasons)

    teams: list[Team] = []
    if league_id is not None:
        teams = get_teams(_CACHE_VERSION, league_id)
    team_id: int | None = None
    if teams:
        team_id = st.sidebar.selectbox(
            "Team",
            options=[t.id for t in teams],
            format_func=lambda i: team_names.get(i, str(i)),
        )

    league = next((l for l in leagues if l.id == league_id), None)
    if league is not None:
        st.subheader(league.name)

    standings: list[Standing] = []
    matches: list[Match] = []
    top_scorers: list[PlayerStat] = []
    top_assists: list[PlayerStat] = []
    if season is not None and league_id is not None:
        standings = get_standings(_CACHE_VERSION, league_id, season)
        matches = get_matches(_CACHE_VERSION, league_id, season)
    if season is not None and league_id is not None:
        top_scorers = get_top_scorers(_CACHE_VERSION, league_id, season)
        top_assists = get_top_assists(_CACHE_VERSION, league_id, season)
    live = get_live_matches(_CACHE_VERSION)
    last_ingest = get_last_ingest(_CACHE_VERSION)

    if season is not None:
        st.metric("Standings rows", value=len(standings))
        st.metric("Matches", value=len(matches))
    st.metric("Live matches", value=len(live))
    if last_ingest is not None:
        st.caption(f"Last ingest: {last_ingest.get('finished_at')}")

    tab_overview, tab_standings, tab_fixtures, tab_team_stats, tab_player_stats, tab_search = st.tabs(
        [
            "Overview",
            "Standings",
            "Fixtures/Results",
            "Team stats",
            "Player stats",
            "Search",
        ]
    )
    with tab_overview:
        _render_overview_tab(league, matches, live, last_ingest, team_names)
    with tab_standings:
        _render_standings_tab(standings, team_names)
    with tab_fixtures:
        _render_fixtures_tab(matches, team_names)
    with tab_team_stats:
        _render_team_stats_tab(team_id, league_id, season, version=_CACHE_VERSION)
    with tab_player_stats:
        _render_player_stats_tab(top_scorers, top_assists, players)
    with tab_search:
        _render_search_tab(players, all_teams, leagues)

    refresh = st.sidebar.button("Refresh")
    if refresh:
        ids = [league_id] if league_id is not None else [l.id for l in leagues]
        _handle_refresh(ids)
