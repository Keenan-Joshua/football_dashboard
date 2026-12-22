# AGENTS.md

Guidance for AI coding agents (and humans) working in this repository.

## Project overview
Personal football (soccer) dashboard.
- **Data source:** FotMob, accessed via the `fotmob-wrapper` Python package (pinned to `==0.0.5`; 0.0.x is not semver-stable).
- **Pipeline:** FotMob (async) → fetchers → normalizers → SQLite (stdlib) → Streamlit UI.
- **Stack:** Python >= 3.10, Streamlit, pytest, ruff. No ORM, no frontend build step.

## Repository layout
- `src/fbd/` — main package:
  - `models.py` — domain dataclasses (League, Team, Match, Standing, TeamStat, PlayerStat).
  - `config.py` — paths, defaults (default leagues, timezone, DB path, rate limits), logging helpers.
  - `client.py` — async FotMob client factory (`create_fotmob_client`), honors `proxy_url`/`FOTMOB_PROXY`.
  - `fetchers.py` — thin async wrappers over the fotmob-wrapper API; persist raw payloads to `data/raw/`.
  - `normalize.py` — raw FotMob JSON → domain models (tolerant `.get()` access).
  - `store.py` — SQLite schema + repository (idempotent upserts, query helpers).
  - `ingest.py` — orchestration: resolve leagues → season → fixtures/standings/teams/stats → store.
  - `cli.py`, `__main__.py` — entry convention: `python -m fbd <subcommand>`.
- `app.py` — Streamlit entry point (`streamlit run app.py`), imports from `src/fbd/dashboard.py`.
- `tests/` — pytest suite; recorded JSON fixtures in `tests/fixtures/`.

## Commands
- Install: `python -m pip install -e .`
- Ingest: `python -m fbd ingest [--leagues "47,130"] ...`
- Dashboard: `streamlit run app.py`
- Lint: `ruff check .`
- Test: `pytest -q`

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

## Gotchas
- FotMob anti-bot: the wrapper needs the `x-mas` token from a proxy. Built-in proxy is used by default; if it fails, pass a working `proxy_url` (a URL returning `{"x-mas": "..."}`) to the client factory.
- The live FotMob API may block non-browser clients (Turnstile); live data verification may not be possible from every network.
