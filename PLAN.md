# Personal Football Dashboard — Implementation Plan

FotMob → SQLite → Streamlit. Pipeline: FotMob (async) → fetchers → normalizers → SQLite (stdlib) → Streamlit UI.

S ≈ 1–2h, M ≈ 2–6h, L ≈ 6–16h. All paths relative to /home/keenan/projects/football_dashboard.

## Summary — decisions and changes vs. the previous plan
- Fixed dependency bugs: client-factory task now depends on config (previously read FOTMOB_PROXY before config.py existed); dashboard shell now depends on ingest + CLI, not on a verification task.
- Schema fixes: added season to matches, standings, team_stats, player_stats, and made it part of the PK for the three stats/standings tables; replaced teams.league_id with a team_leagues join table; added indexes, WAL mode, and an ingest_log table.
- Added missing reliability tasks: rate limiter + retry/backoff wrapper; raw payload persistence; partial-failure semantics in IngestResult; logging setup.
- Moved minimal fixture capture into Phase 2 so the normalization layer isn't blocked on Phase 6.
- Split the oversized dashboard-pages task into three M-sized tasks.
- Added today's-matches ingest so the Overview "live matches" card has a data path; get_matches_by_date marked optional for v1.
- Streamlit specifics: subprocess-based refresh (avoids asyncio/Streamlit event-loop conflict), @st.cache_data with explicit invalidation, empty-state handling.
- Pinning: fotmob-wrapper==0.0.5 (exact, not >=, since 0.0.x is not semver-stable) plus a lockfile.
- Entry convention: python -m fbd <subcommand>; --league-name kept only if a static map exists, otherwise IDs only.
- AGENTS.md content expanded to match the guardrails discussed earlier.
- Endpoint registry correction: removed `standings` and `get_league_fixtures` from ENDPOINTS (the league page's table/fixtures are reachable via get_league); `_team_stats_params`/`_player_stats_params` now use `.get()` defaults (is_team_sub_tab default False, season_id default "0-1"); registry now has 8 endpoint-backed entries.

## Phase 0 — Scaffolding & configuration

### 1. Create project skeleton (pyproject, package layout, README, .gitignore, AGENTS.md)

**Description:** initialize a Python project (setuptools, src-layout) with package name fbd, minimal metadata, README, .gitignore (.venv/, __pycache__/, *.db, data/, .pytest_cache/, .ruff_cache/, .env). AGENTS.md created with: commands (pip install -e ., python -m fbd ingest ..., streamlit run app.py, pytest, ruff), layout, data-source constraints (FotMob ToS risk, rate-limit budgets, no API calls from Streamlit handlers, never commit .env), and guardrails (do not raise rate limits; do not add HTML scraping of FBref/FotMob; do not add Selenium/Playwright; keep fotmob-wrapper optional/gated behind a flag; no paid APIs).

**Affected files:** pyproject.toml, .gitignore, README.md, src/fbd/__init__.py, AGENTS.md

**Dependencies:** none

**Effort:** S (1–2h)

**Verify:** python -m pip install -e . succeeds; python -c "import fbd" works.

### 2. Pin dependencies + generate lockfile

**Description:** pin fotmob-wrapper==0.0.5 exactly (0.0.x bumps can break). Add streamlit, pytest, pytest-asyncio, ruff. Confirm whether aiohttp is a direct import anywhere in src/fbd/; if the wrapper supplies its own HTTP client, do not add it. Generate a lockfile (pip freeze > requirements.lock or pip-tools) so the environment is reproducible. pyproject.toml is the single source of truth; requirements.txt is -e . plus the lock.

**Affected files:** pyproject.toml, requirements.txt, requirements.lock

**Dependencies:** 1

**Effort:** S (1h)

**Verify:** fresh venv pip install -r requirements.txt resolves; pip show fotmob-wrapper reports 0.0.5.

### 3. Config module (paths, defaults, timezone, rate limits, proxy env var) + logging setup

**Description:** constants — DB_PATH = data/fbd.db, RAW_DIR = data/raw, DEFAULT_LEAGUES = [47], DEFAULT_TIMEZONE = "Europe/London", FOTMOB_PROXY_ENV = "FOTMOB_PROXY", rate-limit defaults (REQUESTS_PER_SECOND = 1.0, MAX_CONCURRENCY = 2, MAX_RETRIES = 3, BACKOFF_BASE_SECONDS = 2.0), LEAGUE_NAME_TO_ID static map (optional; powers --league-name). Logging: configure_logging(level) with --verbose mapping, timestamp + module in format, stderr handler. Env read via os.environ; no secrets in code.

**Affected files:** src/fbd/config.py, src/fbd/logging.py

**Dependencies:** 1

**Effort:** S (1–2h)

**Verify:** from fbd.config import DB_PATH, DEFAULT_LEAGUES, REQUESTS_PER_SECOND works; configure_logging("INFO") emits to stderr.

## Phase 1 — Domain model

### 4. Domain dataclasses (League, Team, Match, Standing, TeamStat, PlayerStat, MatchStatus enum)

**Description:** typed models. League (id, name, country, logo); Team (id, name, short_name, logo, country); Match (id, league_id, season, home_team_id, away_team_id, kickoff ISO, status enum scheduled/live/finished, home_score, away_score, competition, round); Standing (league_id, season, team_id, position, played, won, drawn, lost, gf, ga, gd, points, form); TeamStat / PlayerStat (entity id, league_id, season, typed columns, raw: dict). Use dataclasses or pydantic; keep from __future__ import annotations.

**Affected files:** src/fbd/models.py

**Dependencies:** 1

**Effort:** M (2–4h)

**Verify:** dataclasses instantiate; pytest importable.

## Phase 2 — FotMob client, rate limiting, fetchers

### 5. Create FotMob client factory

**Description:** create_fotmob_client(proxy_url=None) returns an async context manager wrapping fotmob.FotMob. Proxy resolution order: explicit arg → FOTMOB_PROXY env → wrapper's built-in proxy. Token fetch is lazy (no network on construction). Pass through raw_url to the wrapper's _get only if task 2's inspection confirmed what it does — confirm 0.0.5 raw_url semantics before relying on it (see Open Questions).

**Affected files:** src/fbd/client.py

**Dependencies:** 2, 3

**Effort:** S (1h)

**Verify:** create_fotmob_client() returns an async CM; env/arg plumbing works without network.

### 6. Rate limiter + retry/backoff wrapper

**Description:** async def guarded(fetch_fn, *, sem, rate) — asyncio.Semaphore(MAX_CONCURRENCY) for concurrency, inter-request sleep at REQUESTS_PER_SECOND, exponential backoff on 403/429/5xx up to MAX_RETRIES with jitter. No retry on other 4xx. Single choke point all fetchers go through.

**Affected files:** src/fbd/ratelimit.py

**Dependencies:** 3

**Effort:** S–M (1–3h)

**Verify:** unit test with fake coroutines — respects cadence, backs off, stops after max retries, does not retry on 400.

### 7. Write fetchers (one function per FotMob API method)

**Description:** get_league, get_league_current_season, get_team, get_team_fixtures, get_team_stats, search_player, get_player, player_stats, todays_games. Optional (v1-unused, keep for future): get_matches_by_date. Each fetcher awaits a raw payload from the client (via guarded(...); raw payloads are persisted to data/raw/fotmob/<UTC timestamp>/<method>.json by the Transport's DiskCache), then hands the payload to normalize.parse_* and returns the parsed domain object(s) (e.g. list[Standing], list[Match], str for the current season). (standings and get_league_fixtures are derived from get_league in fetchers.py, not endpoint-backed).

**Affected files:** src/fbd/fetchers.py

**Dependencies:** 5, 6

**Effort:** M (3–5h)

**Verify:** signatures match wrapper API (inspect); raw files written on each call (fake client).

### 8. Capture minimal real payloads for normalization tests

**Description:** fetch and save 3–4 representative responses (league info, standings, a fixture list, one team) into tests/fixtures/*.json, with a sidecar tests/fixtures/manifest.json recording which are real vs synthetic and capture date. If live API is unreachable (anti-bot), write synthetic payloads derived from the wrapper's source/docs and mark them "synthetic": true in the manifest; task 17 replaces them.

**Affected files:** tests/fixtures/*.json, tests/fixtures/manifest.json, tests/fixtures/README.md

**Dependencies:** 7 (or wrapper source if blocked)

**Effort:** S–M (1–4h, blocked on API reachability)

**Verify:** files exist and are valid JSON; manifest lists each.

### 9. Write normalization layer (raw FotMob JSON → domain models)

**Description:** tolerant parsers for matches, standings, team stats, player stats. Use .get() with fallbacks; unknown keys go into raw. Handle missing season/score/status gracefully (do not raise on absent optional fields).

**Affected files:** src/fbd/normalize.py

**Dependencies:** 4, 8

**Effort:** M (3–5h)

**Verify:** unit tests against tests/fixtures/*.json (no network).

## Phase 3 — Storage (SQLite)

### 10. Create SQLite schema + store module

**Description:** stdlib sqlite3; set PRAGMA journal_mode=WAL and PRAGMA foreign_keys=ON in init_db. Tables:

leagues(id PK, name, country, logo)

teams(id PK, name, short_name, logo, country)

team_leagues(team_id, league_id, PK(team_id, league_id))

matches(id PK, league_id, season, home_team_id, away_team_id, kickoff, status, home_score, away_score, competition, round)

standings(league_id, season, team_id, position, played, won, drawn, lost, gf, ga, gd, points, form, PK(league_id, season, team_id))

team_stats(team_id, league_id, season, <typed cols>, raw JSON, PK(team_id, league_id, season))

player_stats(player_id, league_id, season, <typed cols>, raw JSON, PK(player_id, league_id, season))

ingest_log(id INTEGER PK AUTOINCREMENT, source, method, started_at, finished_at, status, records, error)

Indexes: matches(league_id, season, kickoff), standings(league_id, season), team_stats(league_id, season), player_stats(league_id, season), team_leagues(league_id). DDL idempotent (CREATE TABLE IF NOT EXISTS).

**Affected files:** src/fbd/store.py (schema inline or in src/fbd/db/schema.sql)

**Dependencies:** 4

**Effort:** M (3–5h)

**Verify:** init_db(path) creates expected tables/indexes; WAL pragma set; re-run is a no-op.

### 11. Repository upserts + query helpers

**Description:** save_* via INSERT ... ON CONFLICT ... DO UPDATE (idempotent, season-aware keys). Queries: get_leagues, get_matches_for_league(league_id, season, *, upcoming=False), get_standings_for_league(league_id, season), get_team_stats(team_id, league_id, season), get_player_stats(league_id, season), top_scorers(league_id, season), top_assists(league_id, season), get_live_matches(), get_last_ingest().

**Affected files:** src/fbd/store.py

**Dependencies:** 10

**Effort:** M (3–5h)

**Verify:** insert twice → no duplicates; changed score updates in place; queries return expected rows (pytest with temp DB).

## Phase 4 — Ingestion orchestration & CLI

### 12. Implement ingest orchestration

**Description:** async def ingest(leagues, options) -> IngestResult. Per league: league info, current season, standings, fixtures for season; team ids from standings/fixtures; team details per team; optional team stats (get_team_stats(team_id, league_id)); optional player stats via search + explicit ids; optional today's matches (todays_games) stored in matches with today's date (feeds the Overview live card). Upserts into all tables. Partial failures: wrap each item in try/except; log to ingest_log; append to IngestResult.errors; continue. Write an ingest_log row per method call. Return IngestResult(counts, errors, duration). --dry-run fetches + validates + reports counts, performs no writes.

**Affected files:** src/fbd/ingest.py

**Dependencies:** 4, 7, 9, 11

**Effort:** M–L (4–7h)

**Verify:** fake client with canned payloads → DB populated with expected counts; one failing fetch does not abort the run; ingest_log populated.

### 13. Add CLI entry points

**Description:** single convention — python -m fbd ingest [--leagues "47,130"] [--league-name "La Liga"] [--season 2024/2025] [--include-stats] [--include-today] [--db PATH] [--dry-run] [--verbose] and python -m fbd list-leagues. --league-name only functional if LEAGUE_NAME_TO_ID exists in config; otherwise error with a pointer to list-leagues. Implemented in src/fbd/cli.py, dispatched from src/fbd/__main__.py (argparse subparsers).

**Affected files:** src/fbd/cli.py, src/fbd/__main__.py

**Dependencies:** 12

**Effort:** M (2–3h)

**Verify:** --help works; list-leagues prints ids; --dry-run performs no writes.

### 14. Verify idempotent refresh + partial-failure behavior

**Description:** re-ingest of identical payloads does not duplicate rows; changed data (score, status) updates in place; a forced fetch error is recorded in ingest_log and IngestResult.errors without losing prior data.

**Affected files:** src/fbd/ingest.py, src/fbd/store.py

**Dependencies:** 12, 13

**Effort:** S (1–2h)

**Verify:** pytest — row counts unchanged after second run; error path recorded.

## Phase 5 — Streamlit dashboard

### 15. Dashboard app shell + data access

**Description:** root app.py (streamlit run app.py); st.set_page_config; sidebar with league selector (from DB), season selector, "Refresh" button. Refresh runs ingest via subprocess (python -m fbd ingest --leagues <ids>) rather than calling the async function directly — avoids asyncio event-loop conflicts with Streamlit and isolates failures. Show spinner + result toast; call st.rerun() on success. All queries via store.py, wrapped in @st.cache_data(ttl=...) with a cache-busting key bumped after refresh. Dashboard is read-only from SQLite.

**Affected files:** app.py, src/fbd/dashboard.py

**Dependencies:** 11, 14

**Effort:** S–M (1–3h)

**Verify:** streamlit run app.py starts without import errors; refresh button triggers ingest and reruns.

### 16. Dashboard pages — Overview + Standings

**Description:** Overview (league cards, next fixtures, live/today matches, last-ingest timestamp, empty-state message when DB is empty); Standings table (position, team, P/W/D/L, GF, GA, GD, Pts, form) with season selector.

**Affected files:** src/fbd/dashboard.py

**Dependencies:** 15

**Effort:** M (2–4h)

**Verify:** renders with canned DB data; empty DB shows guidance text, not a traceback.

### 17. Dashboard pages — Fixtures/Results + Team stats

**Description:** Fixtures/Results (by date/league, home vs away, score, status badge); Team stats (per selected team, season); team selector fed from DB.

**Affected files:** src/fbd/dashboard.py

**Dependencies:** 15, 16

**Effort:** M (2–4h)

**Verify:** renders with canned DB data.

### 18. Dashboard pages — Player stats + Search

**Description:** Player stats (top scorers/assistants for selected league+season); Search across teams/players/leagues from DB only (no network).

**Affected files:** src/fbd/dashboard.py

**Dependencies:** 15, 16

**Effort:** M (2–4h)

**Verify:** renders with canned DB data; search returns DB rows only.

## Phase 6 — Tests, recorded fixtures, docs

### 19. Capture/refresh recorded JSON fixtures

**Description:** replace synthetic payloads from task 8 with real FotMob responses into tests/fixtures/*.json (blocked until live API reachable). Update manifest.json with real/synthetic flag and capture date.

**Affected files:** tests/fixtures/*.json, tests/fixtures/manifest.json

**Dependencies:** 8

**Effort:** S–M (1–3h, blocked until API accessible)

**Verify:** files exist, valid JSON, manifest updated.

### 20. Write pytest suite (offline)

**Description:** tests for models/normalize (fixture JSON), store (temp DB, WAL, idempotency), ingest (fake client, partial failure), CLI arg parsing, ratelimit (fake coroutines).

**Affected files:** tests/test_models.py, tests/test_normalize.py, tests/test_store.py, tests/test_ingest.py, tests/test_cli.py, tests/test_ratelimit.py, tests/conftest.py

**Dependencies:** 4, 6, 9, 10, 11, 12, 13

**Effort:** M–L (5–8h)

**Verify:** pytest -q passes with no network.

### 21. Write README + finalize AGENTS.md

**Description:** install, proxy config (FOTMOB_PROXY), ingest commands, dashboard command, architecture overview, schema overview, notes on fotmob-wrapper pin and ToS risk, offline test path. Cross-check AGENTS.md against final code (commands, layout, guardrails) so they match.

**Affected files:** README.md, AGENTS.md

**Dependencies:** all previous

**Effort:** M (2–3h)

**Verify:** commands copy-paste runnable (minus live API parts).

Total rough effort: ~50–70h. Live-data verification remains blocked in this sandbox (FotMob anti-bot); recorded fixtures + fake-client tests are the offline verification path.

## Open questions (resolve during Phase 0/2)
raw_url semantics in fotmob-wrapper==0.0.5: inspect the wrapper's _get signature to confirm whether raw_url overrides the API base URL (useful for mirrors/testing) or is a response field. Task 5 depends on the answer.

aiohttp as a direct dependency: confirm it's imported in src/fbd/ before adding to task 2's list.

--league-name: decide whether to ship a static LEAGUE_NAME_TO_ID map in config.py (task 3) or drop the flag and require numeric IDs. Current plan supports it only if the map exists.

get_matches_by_date: retained in task 7 but unused in v1 ingest; keep for a future --since option or drop to reduce surface area.
