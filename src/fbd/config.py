"""Configuration constants for the fbd package."""

# Path constants.
DB_PATH = "data/fbd.db"
RAW_DIR = "data/raw"

# Default leagues (FotMob league ids).
DEFAULT_LEAGUES = [47]

# Timezone used for match timestamps.
DEFAULT_TIMEZONE = "Europe/London"

# Environment variable consulted for the FotMob proxy URL.
FOTMOB_PROXY_ENV = "FOTMOB_PROXY"

# Rate-limit / retry budgets (see AGENTS.md: do not raise these).
REQUESTS_PER_SECOND = 1.0
MAX_CONCURRENCY = 2
MAX_RETRIES = 3
BACKOFF_BASE_SECONDS = 2.0

# Static league-name -> id map (no league-name data captured yet).
LEAGUE_NAME_TO_ID = {}
