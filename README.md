# Data Analysis Agent

> **All commands run from the repo root.** The repo root **is** the project — there is no subdirectory to `cd` into (except the one-time UI build in `frontend/`). Every shell block below states its working directory; unless noted, it is the repo root. Every Python command is prefixed with `uv run` — bare `alembic` / `pytest` / `python` will fail unless the venv is manually activated.

## What it is

A local, single-user data-analysis agent. Upload a CSV or Excel file, ask a plain-English question, and get an answer **computed over the full dataset** by DuckDB — with the exact analysis SQL recorded and retrievable so the answer is inspectable, not a black box.

- **Gemini** (LLM) plans a strategy, generates the DuckDB SQL, and summarises the result in plain English.
- **FastAPI + LangGraph** drive the agent loop: profile → plan+generate SQL → execute → bounded SQL-repair retry → summarise → finalize.
- **DuckDB** is the analytics engine (on-disk, scales to millions of rows); **SQLite** stores metadata (datasets, runs, recorded code).
- **Next.js** static UI, served by the backend at `/app`.

Everything runs on your machine. **Raw rows never leave the machine** — only compact column profiles, stats, and small samples are sent to the LLM. If a question genuinely can't be answered, the agent returns an honest "here's what I tried" message, never a fabricated number.

## Prerequisites

- **[uv](https://docs.astral.sh/uv/)** — manages the Python environment and runs every backend command.
- **Node + [pnpm](https://pnpm.io/)** — only needed to build the frontend UI. This repo's frontend was built with **pnpm 10** (Node ≥ 20).

## Setup

Copy the environment template and set your Gemini key.

```bash
# working directory: repo root
cp .env.example .env
```

Then edit `.env` and set **`AGENT_GEMINI_API_KEY`** to a valid Google Gemini API key (format `AIzaSy...`). This is the only required manual step — the file is gitignored and never committed. All other settings have sensible defaults.

## Build the UI once

The frontend is a static export served by the backend. Build it once (rebuild only when the UI changes):

```bash
# working directory: repo root
cd frontend
pnpm install
pnpm build
cd ..
```

This produces `frontend/out/`, which the backend serves at `http://localhost:8001/app/`.

> **Behind a corporate proxy?** If `pnpm install` can't reach `registry.npmjs.org`, try an alternate mirror:
> `pnpm install --registry=https://registry.npmmirror.com` (see [Network notes](#network--environment-notes)).

## Run

From the repo root:

```bash
# working directory: repo root
uv run alembic upgrade head     # apply metadata migrations
uv run alembic current          # MUST print a revision hash (blank = migration did not apply)
uv run python -m src            # boot API + UI on port 8001
```

Then open **http://localhost:8001/app/**.

## How to use it (Phase 1)

1. **Upload** the shipped `sample_data/sales.csv` via the upload zone. You'll see the dataset name, true row count and column count, and the columns (`order_id, region, product, revenue, order_date`) with detected types — computed from the full file.
2. In the question box, type exactly: **`What is the total revenue?`** and click **Ask**.
3. Within a few seconds you get a prominent **plain-English answer** (the true total is **8000.00**), a small **result-preview table**, and a collapsed **"View analysis code"** disclosure that expands to the exact DuckDB SQL that produced the answer.
4. Optionally ask **`What is the total revenue by region?`** to see a multi-row preview.

### Endpoints (Phase 1)

| Method / Path | Purpose |
|---------------|---------|
| `POST /datasets` | Upload & profile a CSV / single-sheet Excel file |
| `GET /datasets/{id}` | Fetch the stored profile |
| `POST /ask` | Run the analysis loop; returns answer, recorded SQL, plan, result preview |
| `GET /runs/{id}` | Run detail, including the recorded analysis code |
| `GET /health` | Health check |

Responses use the envelope `{ "data": ..., "error": null }`. A failed ask still returns HTTP 200 with `status="failed"` and an honest message — never a made-up number.

## What's real vs "Coming soon" (Phase 1)

**Real now:** upload + profile, single-question ask, plain-English answer, result-preview table, recorded-SQL disclosure.

**Labelled stubs** (each shows a muted "Coming soon" badge — these are *not* bugs):

- **Phase 2:** interactive charts, rich sortable result table, live progress steps + elapsed timer, cost meter (tokens + daily total), data-quality flags, CSV export, run history.
- **Phase 3:** dataset library, sessions / follow-up threads, multi-file & multi-sheet analysis, PII masking, deep-dive mode, clarification gate.

## Testing

```bash
# working directory: repo root
uv run pytest
```

Expected: **33 passed, 3 skipped**. The 3 skipped are integration tests that call the **real Gemini API**; they are skipped automatically when the Gemini host is unreachable, and run and assert wherever egress is allowed. Tests run against the production drivers (SQLite for metadata, DuckDB for analytics) — never stubs.

## Network / environment notes

> **NOTE — corporate proxies (e.g. Zscaler).** On a restricted network the following hosts may be **blocked** and must be allow-listed:
>
> - **`generativelanguage.googleapis.com`** — the Gemini API. **Required at runtime** for the ask step. If it's blocked, upload + profile still work, but the ask step returns an honest "couldn't produce a reliable answer" message (never a fabricated number).
> - **`registry.npmjs.org`** — npm/pnpm installs for the UI build. An alternate mirror may work: `pnpm install --registry=https://registry.npmmirror.com`.
> - **`cdn.playwright.dev`** — Playwright browser download for the frontend E2E smoke.
> - **GitHub git-push** — for pushing changes.
