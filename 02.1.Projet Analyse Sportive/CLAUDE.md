# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

AI-Driven Performance Engine: a French-language Streamlit app on runners' training load and injuries, also meant as a learning reference. `README.md` covers setup; `GUIDE_APPRENTISSAGE_PAS_A_PAS.md` is the tutorial and must stay in step with the code. Code, comments and UI are in French.

## Commands

Run from this folder, with a Python 3.11-3.13 environment (the Homebrew default, 3.15, is untested). Keep virtualenvs outside iCloud.

```bash
pip install -r requirements.txt
python -m src.ingestion          # rebuild data/sport.duckdb
streamlit run app.py
pytest                           # builds a temporary DB; no network, no API key
pytest tests/test_analytics.py::test_acwr_calcule_a_la_main
```

No linter is configured. The git root is the parent folder, shared with `../Portfolio/`. Quote paths: they contain spaces.

## Architecture

CSV -> raw DuckDB tables -> SQL unpivot -> Pydantic per row -> Pandas indicators -> DuckDB (`src/ingestion.py`, atomic file replace). The app only reads, through `src/db.py`. `src/rag_engine.py` combines Chroma retrieval (`knowledge_base.py`) and SQL (`text_to_sql.py`).

- `analytics.py` (pure functions) and `charts.py` know nothing of the DB or Streamlit.
- The alert level is always computed in code, never chosen by the LLM.
- Every LLM step has a rule-based fallback; without `ANTHROPIC_API_KEY` the app runs in demo mode.
- LLM SQL is untrusted: AST check against the `TABLES` allowlist, then a read-only connection without external access. A new table must be added to `TABLES` to be queryable.
- Use `with_structured_output(..., method="json_schema")` and no `temperature`: `claude-opus-5-5` rejects forced tool choice and sampling parameters.
- DuckDB requires identical config for simultaneous connections to one file: open reads via `connexion_lecture` only.

## Data pitfalls (verified)

- **Suffix order is opposite:** day file, no suffix = oldest day (Date-7), `.6` = Date-1; week file, no suffix = most recent week.
- **`-0.01` in `perceived …` means rest day** (exactly when `nr. sessions` = 0). `0.0` is kept as a measurement.
- **Structural leakage:** the 21 days before each injury are removed except the 7-day window, so daily 28-day ACWR never exists before an injury and its absence reveals the label. Use `v_blessure_indicateurs` (weekly 7:21 ACWR) for any load/injury analysis. `jours_historique` leaks too.
- Missing days are unknown, not rest: indicators restart after each gap (`segment`).
- Raw rows are sorted by target and windows overlap: split by athlete or time, never randomly.
- `rel total kms` columns in the week file reach 2×10⁸; unused.
- `Date` is an integer index. `profils` and `sommeil` are synthetic; keep them labelled as such.
