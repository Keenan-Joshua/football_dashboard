"""Logging configuration for the fbd package."""

from __future__ import annotations

import logging
import sys

# Default level used when no explicit level is requested.
DEFAULT_LOG_LEVEL = "INFO"

# Log record format: timestamp + level + module.
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(module)s: %(message)s"

# Standard logging level names accepted by configure_logging().
VALID_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})

# Flag -> level mapping (e.g. for the --verbose CLI flag).
VERBOSE_LEVELS = {"verbose": "DEBUG", "quiet": "WARNING"}

# Internal mapping from level name to logging constant.
_LEVEL_TO_CONSTANT = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}


def configure_logging(level: str | None = None) -> None:
    """Configure logging for the fbd package.

    Args:
        level: A logging level name (e.g. "DEBUG"/"INFO"/"WARNING") or one
            of the flag aliases in ``VERBOSE_LEVELS`` (e.g. "verbose").
            When omitted, defaults to ``DEFAULT_LOG_LEVEL`` ("INFO").
            Unknown strings raise ``ValueError``.

    Idempotent: handlers previously installed (on the root logger and on
    the "fbd" logger) are removed before a single stderr handler is added.
    """
    if level is None:
        level = DEFAULT_LOG_LEVEL
    if level in VERBOSE_LEVELS:
        level = VERBOSE_LEVELS[level]
    try:
        numeric_level = _LEVEL_TO_CONSTANT[level.upper()]
    except (KeyError, AttributeError):
        raise ValueError(f"unknown logging level: {level!r}") from None

    # Remove existing handlers (root and "fbd") so repeated calls do not
    # duplicate handlers.
    for name in (None, "fbd"):
        logger = logging.getLogger(name)
        for handler in list(logger.handlers):
            logger.removeHandler(handler)

    handler = logging.StreamHandler()  # defaults to stderr
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(numeric_level)

    # The "fbd" logger has no handlers of its own; records propagate to
    # the root logger.
    fbd_logger = logging.getLogger("fbd")
    fbd_logger.setLevel(logging.NOTSET)
    fbd_logger.propagate = True


def configure_logging_from_argv(argv: list[str] | None = None) -> None:
    """Configure logging based on CLI flags.

    Recognized flags: ``--verbose`` (DEBUG), ``--quiet`` (WARNING).
    Defaults to INFO when no flag is present.
    """
    args = sys.argv[1:] if argv is None else list(argv)
    for flag in ("--verbose", "-v"):
        if flag in args:
            configure_logging("DEBUG")
            return
    for flag in ("--quiet", "-q"):
        if flag in args:
            configure_logging("WARNING")
            return
    configure_logging(DEFAULT_LOG_LEVEL)


__all__ = ["DEFAULT_LOG_LEVEL", "configure_logging", "configure_logging_from_argv"]
