# Roadmap

A fully-local data-analysis agent: upload tabular data, ask questions in plain English, get a correct answer backed by a real, recorded query.

---

## What This Agent Does

This agent lets a non-technical analyst put a spreadsheet in front of an LLM and ask questions of it in plain English. The user uploads a CSV or Excel file; the agent loads it into a local DuckDB analytics engine, profiles it, and — for each question — plans a strategy, generates a DuckDB SQL query, runs that query over the **full** dataset, and returns a plain-English answer with the exact analysis code recorded for later inspection. Everything runs locally: raw rows never leave the machine, only compact column profiles/stats and small samples are sent to the LLM (Gemini). It replaces the "export to a BI tool / write SQL by hand / nag a data analyst" loop with a single question box.

## Who Uses It

A single power user running the app locally — an operator, analyst, founder, or ops/finance person who has tabular data and questions but does not want to write SQL or wait on an analyst. They want a trustworthy, inspectable answer (they can open the recorded SQL), not a black box, and they care about cost (the tool defaults to Gemini's cheap flash tier and never sends raw rows).

## Core Problem Being Solved

Getting an answer out of a spreadsheet today means either learning SQL/pandas, wrestling a BI tool, or asking someone else and waiting. Pasting data into a general chatbot is worse: it either can't see the whole file, invents numbers, or leaks the raw data. This agent gives full-data, verifiable answers over local files without the raw data ever leaving the machine.

## Success Criteria

- [ ] A user can upload a single CSV/Excel and, with no SQL knowledge, get a correct plain-English answer to a question about it, first try.
- [ ] Numeric answers are computed over the full dataset in DuckDB (a 500k-row fixture's total matches the known ground-truth value), never estimated from a sample.
- [ ] Every answer has a recorded, retrievable analysis query that, run directly against DuckDB, reproduces the result (production-trust / inspectability).
- [ ] Raw rows never leave the machine — only column profiles, stats, and small samples reach the LLM.
- [ ] A genuinely unanswerable question ends with an honest "here's what I tried" message, never a fabricated number.

## What This Agent Does NOT Do (Out of Scope)

- Not a multi-tenant / networked SaaS — it is a localhost single-user tool with no authentication.
- Does not send raw data rows to any third party; no cloud data warehouse.
- Not a dashboard/BI builder — no saved dashboards, scheduled reports, or embedded analytics.
- Does not write back to or mutate the source data — analysis SQL is read-only (`SELECT`/`WITH` only, enforced by guardrail).
- Not a general chatbot — it answers questions grounded in the uploaded dataset(s), not open-world questions.
- No ML model training / forecasting beyond what a SQL query expresses.

## Key Constraints

- **Cost-conscious:** default model is Gemini's cheap flash tier (`gemini-2.5-flash`); happy-path ask makes at most 2 Gemini calls (plan+SQL, then answer) plus at most 1 SQL-repair retry.
- **Privacy:** raw rows stay local; only profiles/stats/small samples reach the LLM (PII masking added in Phase 3).
- **Local single-user:** SQLite for metadata, DuckDB for analytics, no auth, bound to localhost `:8001`.
- **Scale:** analytics must handle millions of rows on-disk (DuckDB streaming), never loading full data into Python memory.
- **Real-key testing:** gates run against the real Gemini API via `AGENT_GEMINI_API_KEY` from `.env` and the production DB drivers (SQLite + DuckDB), never stubs.

## Phases of Development

> **Phase 1 is the smallest first-time-right user-testable win.** Its backend is minimal but REAL on the one core path (no fake data on the tested path). Its frontend is visually complete: real UI for the one working path PLUS clearly-labelled NON-FUNCTIONAL stubs for everything coming later. Each later phase wires those stubs into real functionality. Capabilities and their phase mapping live in [capabilities/index.md](capabilities/index.md); the data model / migration plan in [data.md](data.md); the API surface in [api.md](api.md); the agent graph in [agent.md](agent.md).

### Phase 1 — Upload → Ask → Answer

- **Goal:** A user uploads a **single** CSV/Excel file, types **one** plain-English question, and gets a correct plain-English answer computed over the full dataset — with the analysis SQL **recorded and retrievable** (shown behind a "View analysis code" disclosure, not inline). Proves the whole spine: upload → profile → Gemini plans+generates SQL → DuckDB executes (with bounded SQL-repair retry) → Gemini summarises → answer. The LangGraph skeleton is wired day one with the plan/execute/retry/answer nodes REAL; later-phase nodes are declared but passthrough/stubbed. Delivers capabilities [dataset-ingestion](capabilities/dataset-ingestion.md) and [conversational-analysis](capabilities/conversational-analysis.md).
- **Independent slices (parallel build units):**
  - `schema-migration` (backend) — creates the `datasets` table and extends `runs` with the Phase-1 analysis columns. **deps: none.**
  - `analytics-engine` (backend) — DuckDB load (CSV / first-sheet Excel) + profiling + read-only SQL execution helpers, path/table-name in, data out (no model imports). **deps: none.**
  - `ingest-api` (backend) — `POST /datasets`, `GET /datasets/{id}`: store upload, call the analytics engine, write the `datasets` row, return the profile. **deps: `schema-migration`, `analytics-engine`.**
  - `agent-loop` (backend) — replaces the `transform_text` slot with the real graph (profile → plan+generate SQL → execute → retry → summarise → finalize / handle_error), the prompts, `POST /ask`, and `GET /runs/{id}` returning analysis fields. **deps: `schema-migration`, `analytics-engine`.**
  - `frontend-console` (frontend) — the answer-first Analysis Console: real upload + question box + answer panel + "View analysis code" disclosure + basic result-preview table, PLUS all labelled "Coming soon" stubs; plus the Playwright E2E smoke. **deps: none** (builds against the API contract in [api.md](api.md); the gate runs it against the real running backend).
- **Key surfaces / files:**
  - `schema-migration`: `src/db/models.py` (add `Dataset`; extend `Run` with `dataset_id, question, plan, sql, answer, result_json, attempts`), `alembic/versions/0002_phase1_analysis.py`.
  - `analytics-engine`: `src/analytics/__init__.py`, `src/analytics/duckdb_engine.py` (load, profile, read-only execute, guardrail helper).
  - `ingest-api`: `src/api/datasets.py`, registration in `src/api/__init__.py`.
  - `agent-loop`: `src/graph/state.py`, `src/graph/nodes.py`, `src/graph/edges.py`, `src/graph/agent.py`, `src/graph/runner.py`, `src/prompts/plan_sql.md`, `src/prompts/retry_sql.md`, `src/prompts/summarize.md`, `src/api/ask.py`, `src/api/runs.py` (extend `GET /runs/{id}`).
  - `frontend-console`: `frontend/src/app/page.tsx`, `frontend/src/app/components/*`, `frontend/tests/e2e/primary-journey.spec.ts`, `frontend/playwright.config.ts`.
  - Shipped test fixture: `sample_data/sales.csv` (a small, human-readable CSV with a numeric column, e.g. `order_id, region, product, revenue, order_date`) plus `tests/fixtures/sales_500k.csv` (or a generator) for the full-data ground-truth assertions.
- **Gate command (exact — real Gemini via `AGENT_GEMINI_API_KEY` from `.env`, production SQLite + DuckDB drivers):**
  ```bash
  # 1. migrate the metadata DB, 2. run the full backend suite (real Gemini),
  uv run alembic upgrade head && uv run pytest
  # 3. build the static frontend,
  cd frontend && pnpm build && cd ..
  # 4. boot the app (serves API + UI at http://localhost:8001/app/),
  uv run python -m src & SERVER_PID=$!
  # wait for readiness, then 5. Playwright live-server smoke against the real app:
  npx wait-on http://localhost:8001/app/ && (cd frontend && pnpm exec playwright test)
  kill $SERVER_PID
  ```
  The Playwright smoke must drive the **primary journey against the real backend**: upload `sample_data/sales.csv`, type the question, and assert a real numeric answer plus the recorded SQL render — not merely HTTP 200.
- **How the user tests it (handoff seed):**
  1. Ensure `.env` has `AGENT_GEMINI_API_KEY=...`.
  2. Build the UI once: `cd frontend && pnpm build && cd ..`.
  3. Migrate + boot: `uv run alembic upgrade head && uv run python -m src`.
  4. Open **http://localhost:8001/app/**.
  5. **Upload** the shipped `sample_data/sales.csv` via the upload zone. **Expected (REAL):** the card shows the dataset name, the true row count and column count, and the column list (`order_id, region, product, revenue, order_date`) with types — computed from the full file, not a guess.
  6. In the question box type exactly: **`What is the total revenue?`** and click Ask. **Expected (REAL):** within a few seconds a prominent plain-English answer stating the total revenue (matching the sum of the `revenue` column in the file), a small result-preview table, and a collapsed **"View analysis code"** disclosure that expands to the exact DuckDB SQL used.
  7. Optionally ask **`What is the total revenue by region?`** to see a multi-row preview.
  8. **Labelled stubs (NOT bugs — each shows a muted "Coming soon" badge):** interactive chart panel, rich sortable result table, live progress steps + elapsed timer, cost meter (tokens + daily total), data-quality flags, "Download derived CSV", run-history list (all Phase 2); dataset library drawer, sessions / follow-up thread / return-across-days, multi-file & multi-sheet selector, PII masking review, deep-dive toggle, clarification banner (all Phase 3).
  9. **REAL vs stub summary:** real = upload + profile, single-question ask, plain-English answer, result preview, recorded-SQL disclosure. Everything else on screen is a labelled stub.

### Phase 2 — Rich Answers & Trust

- **Goal:** Turn the bare answer into a trustworthy, inspectable answer surface: an auto-selected **chart** and a rich sortable **result table**; **run history** with recorded code, a **live progress + elapsed timer** stream, and a **cost meter** (tokens this query + running daily total); plus **data-quality flags** and one-click **derived-CSV export**. Wires the Phase-1 chart/table/history/cost/quality/export stubs into real features. Delivers [result-table-and-chart](capabilities/result-table-and-chart.md), [run-history-and-cost](capabilities/run-history-and-cost.md), [data-quality-and-export](capabilities/data-quality-and-export.md) (≥3 capabilities).
- **Independent slices (parallel build units):**
  - `p2-migration` (backend) — create `daily_cost`; add `datasets.quality_json`; add `runs.chart_spec_json, tokens_in, tokens_out, cost_usd, duration_ms`. **deps: none.**
  - `analysis-enrichment` (backend) — rule-based chart selection folded into `summarize_answer`, token/cost capture, and the SSE progress stream. **deps: `p2-migration`.**
  - `history-quality-export-api` (backend) — run-history list, CSV export, daily cost, data-quality report, and derive-to-dataset endpoints. **deps: `p2-migration`.**
  - `frontend-rich` (frontend) — Recharts chart panel, sortable result table, run-history list, cost meter, live progress+timer (SSE client), data-quality panel, derived-CSV button; extend the E2E suite. **deps: none** (builds against the [api.md](api.md) Phase-2 contract; gate runs against the real backend).
- **Key surfaces / files:**
  - `p2-migration`: `src/db/models.py`, `alembic/versions/0003_phase2_cost.py`.
  - `analysis-enrichment`: `src/graph/nodes.py` (`summarize_answer` gains `chart_spec` + token/cost), `src/graph/chart.py` (rule-based chart selection), `src/observability/cost.py` (token→USD accounting), `src/api/ask_stream.py` (`GET /ask/stream` SSE).
  - `history-quality-export-api`: `src/api/runs.py` (`GET /runs`, `GET /runs/{id}/export.csv` streaming), `src/api/cost.py` (`GET /cost/daily`), `src/analytics/quality.py` + `src/api/quality.py` (`GET /datasets/{id}/quality`), `src/api/derive.py` (`POST /datasets/{id}/derive`).
  - `frontend-rich`: `frontend/src/app/components/Chart.tsx`, `ResultTable.tsx`, `RunHistory.tsx`, `CostMeter.tsx`, `Progress.tsx`, `QualityPanel.tsx`, `ExportButton.tsx`; `frontend/tests/e2e/*`.
- **Gate command:** `uv run alembic upgrade head && uv run pytest` (real Gemini + real DuckDB/SQLite; asserts token/cost are captured, CSV export streams the full result, and the quality report flags a known-null/dupe fixture), followed by `cd frontend && pnpm build` and the Playwright E2E (chart + sortable table + cost meter + progress render against the running app).
- **How the user tests it (handoff seed):** rebuild the UI (`cd frontend && pnpm build`), boot (`uv run alembic upgrade head && uv run python -m src`), open http://localhost:8001/app/. Upload `sample_data/sales.csv`, ask `What is the total revenue by region?`. **Expected (now REAL):** a bar chart appears beside the answer, the result table is sortable, a live progress list + elapsed timer play during the ask, the cost meter shows tokens-this-query and today's running total, a data-quality panel flags any null/duplicate columns, a "Download derived CSV" button exports the full result, and the run appears in the run-history list (each entry re-opens its recorded SQL). **Still labelled stubs (Phase 3):** dataset library, sessions/follow-ups/return-across-days, multi-file & multi-sheet, PII masking, deep-dive, clarification.

### Phase 3 — Sessions, Library, Privacy & Depth

- **Goal:** Make it a durable, multi-dataset workspace: **persistent sessions** with multi-turn follow-ups that survive restarts (conversational memory); a **dataset library** of uploads + derived tables; **multi-item analysis** across multiple files and Excel sheets (joins); a **PII masking boundary** so flagged samples are redacted before any prompt; and **uncertainty handling** — a clarification gate for ambiguous/expensive questions plus a deep-dive multi-angle mode. Wires the remaining Phase-1 stubs into real features. Delivers [persistent-sessions](capabilities/persistent-sessions.md), [dataset-library](capabilities/dataset-library.md), [multi-item-analysis](capabilities/multi-item-analysis.md), [privacy-pii-masking](capabilities/privacy-pii-masking.md), [clarification-and-deepdive](capabilities/clarification-and-deepdive.md) (≥3 capabilities).
- **Independent slices (parallel build units):**
  - `p3-migration` (backend) — create `sessions`, `messages`; add `datasets.pii_json, workbook_id, session_id, parent_dataset_id`; add `runs.session_id, assumptions_json`. **deps: none.**
  - `privacy-and-uncertainty` (backend) — PII detection + `mask_pii` node, `clarify_gate` and `deep_dive` nodes (as their own node files), the PII report/override endpoints, and the clarify-resume handler. **deps: `p3-migration`.**
  - `library-and-joins` (backend) — dataset library browse/attach/delete, multi-sheet workbook ingest, and multi-table schema summaries + joins for `plan_and_generate_sql`. **deps: `p3-migration`.**
  - `sessions-memory` (backend) — sessions API, turn-history compaction into `history_context`, the `SqliteSaver` checkpointer, the extended `POST /ask` (session_id, dataset_ids[], deep_dive), and the **graph-assembly integration** that wires the new P3 nodes into `agent.py`. **deps: `p3-migration`, `privacy-and-uncertainty`, `library-and-joins`** (integrates their node functions + multi-table schema builder into the graph).
  - `frontend-full` (frontend) — sessions/follow-up thread + open-across-days, library drawer, multi-file/multi-sheet selector, PII masking review panel, deep-dive toggle, clarification banner; extend the E2E suite. **deps: none** (builds against the [api.md](api.md) Phase-3 contract; gate runs against the real backend).
- **Key surfaces / files:**
  - `p3-migration`: `src/db/models.py`, `alembic/versions/0004_phase3_sessions.py`.
  - `privacy-and-uncertainty`: `src/analytics/pii.py`, `src/graph/mask_pii.py`, `src/graph/clarify.py`, `src/graph/deep_dive.py`, `src/api/pii.py` (`GET/PUT /datasets/{id}/pii`), `src/api/clarify.py` (`POST /ask/clarify`), `src/prompts/clarify.md`, `src/prompts/deep_dive.md`.
  - `library-and-joins`: `src/api/library.py` (`GET /library`, `GET /library/{id}`, `POST /library/{id}/attach`, `DELETE /datasets/{id}`), `src/analytics/workbook.py` (multi-sheet ingest), extend `src/analytics/duckdb_engine.py` schema summary for multiple tables.
  - `sessions-memory`: `src/api/sessions.py`, `src/graph/history.py`, `src/graph/checkpoint.py`, `src/graph/agent.py` (assemble P3 nodes + checkpointer), `src/api/ask.py` (extended body).
  - `frontend-full`: `frontend/src/app/components/SessionThread.tsx`, `LibraryDrawer.tsx`, `DatasetSelector.tsx`, `PiiPanel.tsx`, `DeepDiveToggle.tsx`, `ClarifyBanner.tsx`; `frontend/tests/e2e/*`.
- **Gate command:** `uv run alembic upgrade head && uv run pytest` (real Gemini + real DuckDB/SQLite; asserts a follow-up question uses prior-turn context, a session survives a process restart, a two-file join answers correctly, a PII-flagged column is redacted before any prompt is built, and an ambiguous question pauses at the clarification gate and resumes), followed by `cd frontend && pnpm build` and the Playwright E2E covering the session thread + library + clarification flows against the running app.
- **How the user tests it (handoff seed):** rebuild the UI, boot, open http://localhost:8001/app/. Upload two related files (e.g. `sales.csv` + a `regions.csv`), start a **session**, ask a question, then ask a **follow-up** that refers to "those" results — **Expected (REAL):** the follow-up is answered in context of the prior turn; closing and reopening the app restores the thread. Open the **library drawer** to see uploads + derived tables and attach one; ask a question that **joins** both files. Upload a file with an email/phone column and confirm the **PII panel** shows it masked before any prompt is sent (override available). Ask a deliberately ambiguous question and confirm the **clarification banner** appears and resumes on answer; toggle **deep-dive** for a multi-angle answer. **No stubs remain** — every Phase-1 placeholder is now real.

---

> **Assumed (flag for confirmation):**
> - **Assumed:** Three phases total (one foundation + two requirements phases), grouping the nine capabilities as Phase 1 = 2, Phase 2 = 3, Phase 3 = 4 — because a single primary-journey win (upload→ask→answer) is the smallest first-time-right slice and the rest layer on as trust, then durability/privacy/depth.
> - **Assumed:** A small human-readable `sample_data/sales.csv` and a 500k-row ground-truth fixture ship with Phase 1 for testing (columns `order_id, region, product, revenue, order_date`), since the gate needs a full-data total that is observably different from any sample.
> - **Assumed:** Conversational memory (multi-turn follow-ups) is a Phase-3 capability, not Phase 1 — the smallest first-time-right win is single-turn upload→ask→answer, and follow-ups require session persistence + the checkpointer. This is the deliberate deferral called out in [agent.md](agent.md) `## Memory & Context`.
> - **Assumed:** The Phase-1 Playwright smoke uses `npx wait-on` (or an equivalent readiness poll) to wait for `:8001/app/` before running; if the harness prefers a bundled wait helper, swap it in without changing the gate's intent.
