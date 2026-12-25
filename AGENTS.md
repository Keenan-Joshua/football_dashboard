# AGENTS.md

Guidance for AI coding agents (and humans) working in this repository.

## Project overview

Personal football (soccer) dashboard.
- **Data source:** FotMob. Access is via the in-repo layered client in `src/fbd/fotmob/` (HTTP → SSR → browser tiers). The `fotmob-wrapper==0.0.5` dependency is pinned in `pyproject.toml` (0.0.x is not semver-stable).
- **Pipeline:** FotMob (async) → fetchers → normalizers → SQLite (stdlib) → Streamlit UI.
- **Stack:** Python >= 3.10, Streamlit, pytest, ruff. No ORM, no frontend build step.

## Repository layout
- `src/fbd/` — main package:
  - `models.py` — domain dataclasses (League, Team, Match, Standing, TeamStat, PlayerStat, Player) and the `MatchStatus` enum.
  - `config.py` — paths, defaults (default leagues, timezone, DB path, rate limits), logging helpers.
  - `client.py` — async FotMob client factory (`create_fotmob_client`), wires a `RateLimiter` as the transport's rate gate.
  - `fetchers.py` — thin async wrappers over the FotMob client API; raw payloads are persisted to `data/raw/`.
  - `normalize.py` — raw FotMob JSON → domain models (tolerant `.get()` access); includes `parse_player` for player payloads.
  - `store.py` — SQLite schema + repository (idempotent upserts, query helpers).
  - `ingest.py` — orchestration: resolve leagues → season → fixtures/standings/teams → store; player details for the `--player-ids` ids, and optional team stats / player stats / today's matches → store; each step isolated (partial failures recorded, run continues).
  - `ratelimit.py` — concurrency semaphore, request-rate pacing, and retry/backoff (`guarded`).
  - `logging.py` — logging configuration (`configure_logging`).
  - `cli.py`, `__main__.py` — entry convention: `python -m fbd <subcommand>`.
  - `fotmob/` — the layered FotMob client subpackage:
    - `client.py` — public `FotMobClient` facade with raw endpoint methods.
    - `transport.py` — tier orchestration plus disk/in-memory payload caches.
    - `http_tier.py` — Tier 1: plain HTTP against the JSON API.
    - `ssr_tier.py` — Tier 3: extract `__NEXT_DATA__` from server-rendered pages.
    - `browser_tier.py` — Tier 2: headless-browser fallback (optional dependency).
    - `endpoints.py` — endpoint registry (api path, SSR page path, param mapping).
    - `cache.py` — `DiskCache` (raw payload persistence) and `MemoryCache`.
    - `errors.py` — typed exceptions (FetchError, BlockedError, UnsupportedEndpoint, ParseError, NotFoundError).
- `src/fbd/dashboard.py` — Streamlit shell: tabs (Overview, Standings, Fixtures/Results, Team stats, Player stats, Search); sidebar selectors League, Season, Team; Refresh button runs ingest via subprocess.
- `app.py` — Streamlit entry point (`streamlit run app.py`), imports from `fbd.dashboard`.
- `scripts/capture_fixtures.py` — re-captures league/team/player SSR payloads into `tests/fixtures/`.
- `tests/` — pytest suite; recorded JSON fixtures in `tests/fixtures/`.

## Commands
- Install: `python -m pip install -e .`
- Ingest: `python -m fbd ingest [--leagues "47,130"] [--player-ids "10,11"] [--include-stats] [--include-today] [--db PATH] [--dry-run] [--verbose]`
- List leagues: `python -m fbd list-leagues`
- Dashboard: `streamlit run app.py`
- Lint: `ruff check .`
- Test: `pytest -q`

Ingest options:

- `--leagues IDS` — comma-separated FotMob league ids (e.g. `"47,130"`). Defaults to the configured default leagues.
- `--player-ids IDS` — comma-separated player ids (e.g. `"10,11"`). Player details are fetched via the player overview endpoint and stored for these ids.
- `--include-stats` — also fetch and store team and player stats (best-effort: these endpoints have no SSR page and the HTTP tier is blocked by FotMob's anti-bot, so these steps may record error rows in ingest_log).
- `--include-today` — also fetch today's matches.
- `--db PATH` — path to the SQLite database (default: `data/fbd.db`).
- `--dry-run` — fetch and validate only; write nothing.
- `--verbose` — enable DEBUG logging.

## Data-source constraints
- FotMob ToS risk: FotMob's terms may restrict heavy automated access; keep request volume within sane budgets (rate limits configured in `config.py`).
- Rate-limit budgets: respect `REQUESTS_PER_SECOND`, `MAX_CONCURRENCY`, `MAX_RETRIES`, `BACKOFF_BASE_SECONDS` from config; do not raise them.
- No API calls from Streamlit handlers: the dashboard is read-only from SQLite; ingestion happens via subprocess (`python -m fbd ingest ...`) from the Refresh button.
- Never commit `.env`.

## Guardrails
- Do not raise rate limits.
- Do not add HTML scraping of FBref/FotMob.
- Do not add Selenium/Playwright.
- Keep fotmob-wrapper optional/gated behind a flag (so the dashboard works from SQLite without the wrapper installed).

## Conventions
- Python >= 3.10; add type hints; use dataclasses for domain models.
- Async is only needed for FotMob calls (fetchers); store access is sync. Wrap store calls in `asyncio.to_thread(...)` only if they block the loop.
- Never hardcode FotMob JSON keys in UI code; go through `normalize.py`.
- Ingest must be idempotent (upserts keyed on natural keys).
- Dependencies live in `pyproject.toml`/`requirements.txt` (with a lockfile): `fotmob-wrapper==0.0.5`, `streamlit`, `pytest`, `pytest-asyncio`, `ruff`.

## Testing rules
- Unit tests must not hit the network; use recorded JSON in `tests/fixtures/` and a fake client for ingest tests.
- Store tests use a temp DB file.
- Tests for `normalize.parse_player` cover the captured player payload shape and invalid inputs.
- The fixture files are real SSR captures: `league_info.json`, `team.json`, `player.json` (listed in `tests/fixtures/manifest.json`). The search and stats endpoints have no fixture files.

## Gotchas
- FotMob anti-bot: the wrapper needs the `x-mas` token from a proxy. The transport reads the `FOTMOB_PROXY` env var (set it to a URL returning `{"x-mas": "..."}`) when creating its `aiohttp.ClientSession`; alternatively pass a working `proxy_url` to the client factory.
- The live FotMob API may block non-browser clients (Turnstile); live data verification may not be possible from every network.
