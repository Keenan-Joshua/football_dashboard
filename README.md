# fbd — personal football dashboard

FotMob → fetchers → normalizers → SQLite → Streamlit.

A personal football (soccer) dashboard: fetch data from FotMob, normalize it into domain models, store it in SQLite (stdlib), and explore it with a read-only Streamlit UI.

## Commands

- Install: `python -m pip install -e .`
- Ingest: `python -m fbd ingest [--leagues "47,130"] [--player-ids "10,11"] [--include-stats] [--include-today] [--db PATH] [--dry-run] [--verbose]`
- List leagues: `python -m fbd list-leagues`
- Dashboard: `streamlit run app.py`
- Lint: `ruff check .`
- Test: `pytest -q`

Ingest options:

- `--leagues IDS` — comma-separated FotMob league ids (e.g. `"47,130"`). Defaults to the configured default leagues.
- `--player-ids "..."` — Comma-separated player ids (e.g. `"10,11"`). Player details are fetched and stored for these ids.
- `--include-stats` — also fetch and store team and player stats (best-effort: these endpoints have no SSR page and the HTTP tier is blocked by FotMob's anti-bot, so these steps may record error rows in ingest_log).
- `--include-today` — also fetch today's matches.
- `--db PATH` — path to the SQLite database (default: `data/fbd.db`).
- `--dry-run` — fetch and validate only; write nothing.
- `--verbose` — enable DEBUG logging.

`--league-name` is accepted by the CLI but is currently unsupported: `LEAGUE_NAME_TO_ID` is empty (see `python -m fbd list-leagues`).

## Proxy configuration

FotMob's anti-bot protection requires the `x-mas` request signature. Set `FOTMOB_PROXY` to a URL that returns `{"x-mas": "..."}`; the transport reads this env var when creating its `aiohttp.ClientSession`, so the proxy is wired automatically. Alternatively, pass `proxy_url` to the client factory.

## Architecture overview

Pipeline: FotMob (async) → fetchers → normalizers → SQLite (stdlib) → Streamlit UI.

Stages:

1. **Client** (`src/fbd/fotmob/`): layered transport with tiers tried in order — Tier 1 plain HTTP against the JSON API (`http_tier.py`), then Tier 3 SSR (extract `__NEXT_DATA__` from server-rendered pages, `ssr_tier.py`), then Tier 2 headless-browser fallback (`browser_tier.py`, optional dependency). A tier that is blocked, unsupported, unparseable, or missing escalates to the next tier.
2. **Fetchers** (`src/fbd/fetchers.py`): thin async wrappers over the client. Raw payloads are persisted under `data/raw/`.
3. **Normalizers** (`src/fbd/normalize.py`): tolerant raw JSON → domain dataclasses (unknown keys are kept in `raw`).
4. **Store** (`src/fbd/store.py`): SQLite schema (stdlib) + idempotent upserts + query helpers.
5. **Ingest** (`src/fbd/ingest.py`): per-league steps (league info, current season, standings, fixtures, teams, optional player details for the `--player-ids` ids, optional team stats / player stats / today's matches). Each step is isolated: a failing step is recorded in the ingest log and `IngestResult.errors`, and the run continues.
6. **Dashboard** (`app.py` → `src/fbd/dashboard.py`): read-only Streamlit UI. All data access goes through the store; the Refresh button runs `python -m fbd ingest ...` via subprocess.

Module map:

- `src/fbd/config.py` — paths, defaults (default leagues, timezone, DB path, rate limits, proxy env var name).
- `src/fbd/models.py` — domain dataclasses: `League`, `Team`, `Match`, `Standing`, `TeamStat`, `PlayerStat`, `Player`, and the `MatchStatus` enum.
- `src/fbd/logging.py` — logging setup (`configure_logging`).
- `src/fbd/ratelimit.py` — concurrency semaphore, request-rate pacing, and retry/backoff (`guarded`).
- `src/fbd/client.py` — async FotMob client factory (`create_fotmob_client`).
- `src/fbd/fotmob/` — the layered FotMob client:
  - `client.py` — public `FotMobClient` facade with raw endpoint methods.
  - `transport.py` — tier orchestration plus disk/in-memory payload caches.
  - `http_tier.py`, `ssr_tier.py`, `browser_tier.py` — the three tiers.
  - `endpoints.py` — endpoint registry (API path, SSR page path, param mapping).
  - `cache.py` — `DiskCache` (raw payload persistence) and `MemoryCache`.
  - `errors.py` — typed exceptions (`FetchError`, `BlockedError`, `UnsupportedEndpoint`, `ParseError`, `NotFoundError`).
- `src/fbd/fetchers.py` — thin async fetch wrappers.
- `src/fbd/normalize.py` — raw FotMob JSON → domain models.
- `src/fbd/store.py` — SQLite schema + repository.
- `src/fbd/ingest.py` — ingest orchestration.
- `src/fbd/cli.py`, `src/fbd/__main__.py` — entry convention: `python -m fbd <subcommand>`.
- `src/fbd/dashboard.py` — Streamlit shell (tabs: Overview, Standings, Fixtures/Results, Team stats, Player stats, Search; sidebar selectors League, Season, Team; Refresh button).
- `app.py` — Streamlit entry point (`streamlit run app.py`).
- `scripts/capture_fixtures.py` — re-captures league/team/player SSR payloads into `tests/fixtures/`.

## Schema overview

Tables (created idempotently by `store.init_db`, which sets WAL mode and enables foreign keys on the schema connection):

| Table | Columns | Key / notes |
| --- | --- | --- |
| `leagues` | `id`, `name`, `country`, `logo` | `id` is the primary key. |
| `teams` | `id`, `name`, `short_name`, `logo`, `country` | `id` is the primary key. |
| `team_leagues` | `team_id`, `league_id` | Composite primary key `(team_id, league_id)`; team↔league association. |
| `players` | `id`, `name`, `short_name`, `country` | `id` is the primary key. |
| `matches` | `id`, `league_id`, `season`, `home_team_id`, `away_team_id`, `kickoff`, `status`, `home_score`, `away_score`, `competition`, `round` | `id` is the primary key; `status` is a `MatchStatus` string (`scheduled`/`live`/`finished`). `season` can be null (e.g. today's matches). |
| `standings` | `league_id`, `season`, `team_id`, `position`, `played`, `won`, `drawn`, `lost`, `gf`, `ga`, `gd`, `points`, `form` | Primary key `(league_id, season, team_id)`; `form` is stored as JSON text. |
| `team_stats` | `team_id`, `league_id`, `season`, `raw` | Primary key `(team_id, league_id, season)`; `raw` holds the JSON stat payload. |
| `player_stats` | `player_id`, `league_id`, `season`, `raw` | Primary key `(player_id, league_id, season)`; `raw` holds the JSON stat payload. |
| `ingest_log` | `id`, `source`, `method`, `started_at`, `finished_at`, `status`, `records`, `error` | One row per ingest step (status `ok` or `error`). |

Indexes: `matches (league_id, season, kickoff)`, `standings (league_id, season)`, `team_stats (league_id, season)`, `player_stats (league_id, season)`, and `team_leagues (league_id)`.

## Notes on the fotmob-wrapper pin and FotMob ToS risk

- Dependencies are pinned in `pyproject.toml`: `fotmob-wrapper==0.0.5` (exact pin; 0.0.x is not semver-stable). A lockfile (`requirements.lock`) is also provided.
- FotMob ToS risk: FotMob's terms may restrict heavy automated access. Keep request volume within sane budgets (rate limits configured in `src/fbd/config.py`: `REQUESTS_PER_SECOND=1.0`, `MAX_CONCURRENCY=2`, `MAX_RETRIES=3`, `BACKOFF_BASE_SECONDS=2.0`). Do not add HTML scraping of FBref/FotMob, Selenium/Playwright, or any paid APIs.

## Offline test path

- Unit tests do not hit the network. They use the recorded JSON fixtures in `tests/fixtures/`: `league_info.json`, `team.json`, and `player.json` (real SSR captures; `tests/fixtures/manifest.json` lists them; see `tests/fixtures/README.md`).
- Standings and fixtures are subtrees of the league payload. The search and stats endpoints have no fixture files.
- Ingest tests use a fake client; store tests use a temp DB file.
- Live API verification may be blocked by FotMob anti-bot (Turnstile).

See `AGENTS.md` for project conventions and guardrails.
