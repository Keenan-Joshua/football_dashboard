# fbd — personal football dashboard

FotMob (async) → fetchers → normalizers → SQLite (stdlib) → Streamlit UI.

## Commands

- Install: `python -m pip install -e .`
- Ingest: `python -m fbd ingest [--leagues "47,130"] ...`
- Dashboard: `streamlit run app.py`
- Lint: `ruff check .`
- Test: `pytest -q`

See `AGENTS.md` for project conventions and guardrails.
