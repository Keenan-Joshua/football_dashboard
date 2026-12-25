"""Command-line entry points for fbd.

Convention: ``python -m fbd <subcommand>``. Subcommands: ``ingest``
and ``list-leagues``.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from . import config
from . import ingest as ingest_mod
from .logging import configure_logging

__all__ = ["main"]

# Error message used when --league-name is requested but no
# LEAGUE_NAME_TO_ID map is configured.
_LEAGUE_NAME_ERROR = (
    "error: --league-name is not supported: "
    "LEAGUE_NAME_TO_ID is not configured "
    "(see `python -m fbd list-leagues`)"
)


def _build_parser() -> argparse.ArgumentParser:
    """Build the argument parser with the ingest/list-leagues subparsers."""
    parser = argparse.ArgumentParser(
        prog="fbd",
        description=(
            "Personal football dashboard: ingest from FotMob "
            "and list leagues."
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    ingest_parser = subparsers.add_parser(
        "ingest", help="Fetch, normalize and store league data."
    )
    ingest_parser.add_argument(
        "--leagues",
        metavar="IDS",
        default=None,
        help='Comma-separated league ids (e.g. "47,130"). '
        "Defaults to the configured default leagues.",
    )
    ingest_parser.add_argument(
        "--league-name",
        dest="league_name",
        default=None,
        help="League name (only supported when LEAGUE_NAME_TO_ID is configured).",
    )
    ingest_parser.add_argument(
        "--player-ids",
        default=None,
        help="Comma-separated player ids (e.g. \"10,11\"). "
        "Player details are fetched and stored for these ids.",
    )
    ingest_parser.add_argument(
        "--include-stats",
        action="store_true",
        help="Include team and player stats.",
    )
    ingest_parser.add_argument(
        "--include-today",
        action="store_true",
        help="Include today's matches.",
    )
    ingest_parser.add_argument(
        "--db",
        default=None,
        help="Path to the SQLite database.",
    )
    ingest_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run the ingest without writing to the database.",
    )
    ingest_parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable DEBUG logging.",
    )

    subparsers.add_parser(
        "list-leagues", help="Print the configured league ids."
    )

    return parser


def _parse_leagues(spec: str | None) -> list[int]:
    """Parse the --leagues option into a list of ints.

    When no spec is given, the configured default leagues are used.
    """
    if not spec:
        return list(config.DEFAULT_LEAGUES)
    return [int(part.strip()) for part in spec.split(",") if part.strip()]


def _parse_player_ids(spec: str | None) -> list[int]:
    """Parse the --player-ids option into a list of ints.

    When no spec is given, an empty list is returned.
    """
    if not spec:
        return []
    return [int(part.strip()) for part in spec.split(",") if part.strip()]


def _run_ingest(args: argparse.Namespace) -> None:
    """Run the ingest pipeline for the parsed arguments."""
    if args.league_name is not None and not config.LEAGUE_NAME_TO_ID:
        print(_LEAGUE_NAME_ERROR, file=sys.stderr)
        raise SystemExit(2)

    leagues = _parse_leagues(args.leagues)
    options = ingest_mod.IngestOptions(
        db=args.db,
        include_stats=args.include_stats,
        include_today=args.include_today,
        dry_run=args.dry_run,
        player_ids=_parse_player_ids(args.player_ids),
    )
    result = asyncio.run(ingest_mod.ingest(leagues, options))

    print(result.counts)
    for error in result.errors:
        print(error.message)


def _run_list_leagues() -> None:
    """Print the configured league ids (and name->id mappings if any)."""
    for league_id in config.DEFAULT_LEAGUES:
        print(league_id)
    if config.LEAGUE_NAME_TO_ID:
        for name, league_id in config.LEAGUE_NAME_TO_ID.items():
            print(f"{name}: {league_id}")


def main(argv: list[str] | None = None) -> None:
    """Entry point for ``python -m fbd``.

    Args:
        argv: Command-line arguments (defaults to ``sys.argv[1:]``).
    """
    parser = _build_parser()
    args = parser.parse_args(argv)

    # --verbose is only defined on the ingest subparser; anything
    # else (e.g. list-leagues) uses the default INFO level.
    if getattr(args, "verbose", False):
        configure_logging("DEBUG")
    else:
        configure_logging(None)

    if args.command == "ingest":
        _run_ingest(args)
    elif args.command == "list-leagues":
        _run_list_leagues()
