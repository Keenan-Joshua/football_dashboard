"""Domain dataclasses for the fbd package.

These are plain value objects shared by the fetchers, normalizers, and
store. They are intentionally simple dataclasses (no pydantic). Raw
FotMob payloads are carried in ``raw`` dicts on the stat models until
real payload shapes are captured in ``tests/fixtures/``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class MatchStatus(str, Enum):
    """Lifecycle status of a match."""

    SCHEDULED = "scheduled"
    LIVE = "live"
    FINISHED = "finished"


@dataclass
class League:
    """A league (e.g. Premier League, id 47)."""

    id: int
    name: str
    country: str | None = None
    logo: str | None = None


@dataclass
class Team:
    """A team (e.g. Manchester United)."""

    id: int
    name: str
    short_name: str | None = None
    logo: str | None = None
    country: str | None = None


@dataclass
class Match:
    """A fixture, identified by ids plus a kickoff ISO string."""

    id: int
    league_id: int
    season: str | None
    home_team_id: int
    away_team_id: int
    kickoff: str | None = None
    status: MatchStatus = MatchStatus.SCHEDULED
    home_score: int | None = None
    away_score: int | None = None
    competition: str | None = None
    round: int | None = None


@dataclass
class Standing:
    """League standings row for one team in one season.

    ``gd`` is normally derived from ``gf``/``ga`` (``gf - ga``); it is
    also accepted explicitly and kept when both are provided.
    """

    league_id: int
    season: str
    team_id: int
    position: int
    played: int
    won: int
    drawn: int
    lost: int
    gf: int | None = None
    ga: int | None = None
    gd: int | None = None
    points: int | None = None
    form: list[str] | None = None

    def __post_init__(self) -> None:
        if self.gd is None and self.gf is not None and self.ga is not None:
            self.gd = self.gf - self.ga


# Typed stat columns cannot be assumed yet: no real FotMob stat payload
# has been captured (see tests/fixtures). They will be added as fields
# here once payloads are captured.
@dataclass
class TeamStat:
    """Aggregated per-team statistics for one team in one season."""

    team_id: int
    league_id: int
    season: str
    raw: dict = field(default_factory=dict)


@dataclass
class PlayerStat:
    """Aggregated per-player statistics for one player in one season."""

    player_id: int
    league_id: int
    season: str
    raw: dict = field(default_factory=dict)


@dataclass
class Player:
    """A player (e.g. from a player overview payload)."""

    id: int
    name: str
    short_name: str | None = None
    country: str | None = None


__all__ = [
    "League",
    "Match",
    "MatchStatus",
    "Player",
    "PlayerStat",
    "Standing",
    "Team",
    "TeamStat",
]
