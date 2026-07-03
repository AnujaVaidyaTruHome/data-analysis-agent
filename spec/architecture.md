# Architecture

A fully-local data-analysis agent: upload tabular data, ask questions in plain English, get an answer backed by a real query. All computation runs on the local server; only tiny profiles/samples ever reach the LLM.

---

## System Overview

A single power user runs the app locally. A Next.js UI (static export, served by the backend at `:8001/app/`) talks to a FastAPI backend. Uploaded files are stored on disk and loaded into an **on-disk DuckDB** analytics database (the engine that scales to millions of rows). Application metadata — datasets, sessions, message history, run history with recorded analysis code, tokens/cost — lives in **SQLite via SQLAlchemy/Alembic**. Each question is handled by a **LangGraph** agent that plans a strategy, generates DuckDB SQL, executes it over the on-disk data (with a retry loop), and summarises a plain-English answer using **Gemini**. Raw rows never leave the machine; only column profiles, stats, and small (later PII-masked) samples are sent to the LLM.

## Component Map

```
[Next.js UI  :8001/app/]
        │  fetch (same origin)
        ▼
[FastAPI backend  :8001]
   ├── /datasets   ── ingest ──► [Local disk: data/uploads/]
   │                             [DuckDB: data/analytics.duckdb]  ◄─ millions of rows, on-disk
   ├── /ask        ── invoke ──► [LangGraph agent] ──► [Gemini]  (plan+SQL, answer)
   │                                   │  SQL
   │                                   ▼
   │                             [DuckDB execute]
   └── /runs /library /sessions /cost ──► [SQLite via SQLAlchemy] (metadata, history, cost)
                                          [data/audit/audit.log]   (per-query audit trail)
```

## Layers

| Layer | Responsibility |
|-------|----------------|
| UI (Next.js static export) | Upload, question box, answer-first view; labelled stubs for later features |
| API (FastAPI, `src/api/`) | HTTP surface: datasets, ask, runs, library, sessions, cost; static mount at `/app` |
| Agent (LangGraph, `src/graph/`) | Plan → generate SQL → execute (DuckDB) → retry → summarise → finalize |
| Analytics engine (DuckDB, `src/analytics/`) | On-disk tables per dataset; full-data SQL; streaming CSV export |
| Metadata store (SQLite + SQLAlchemy, `src/db/`) | datasets, sessions, messages, runs (recorded code + cost) |
| LLM (Gemini, `src/llm/`) | Plan/SQL generation, answer summarisation, SQL-repair |
| Observability (`src/observability/`) | Structured logs, per-run token/cost, audit log, progress events |

## Data Flow (Phase-1 primary journey)

1. **Trigger:** user uploads a CSV/Excel via `POST /datasets`.
2. Backend stores the file under `data/uploads/{dataset_id}/`, loads it into a DuckDB table, profiles it (columns/types/stats via DuckDB aggregates), and writes a `datasets` row.
3. User asks a question via `POST /ask` (`dataset_id`, `question`).
4. LangGraph agent: **profile_dataset** (build schema summary) → **plan_and_generate_sql** (1 Gemini call → `{plan, sql}`) → **execute_sql** (DuckDB over full data) → on SQL error, **retry_sql** (Gemini fixes SQL) up to N attempts → **summarize_answer** (1 Gemini call → plain English from the small result preview) → **finalize** (persist run + recorded SQL).
5. **Output:** plain-English answer + result preview + `run_id`; the exact SQL is recorded and retrievable (not shown inline).

## External Dependencies

| Dependency | Purpose | Failure Mode |
|------------|---------|--------------|
| Google Gemini API | plan/SQL generation, answer, SQL-repair | run set to `failed`, honest "here's what I tried"; ret/backoff on transient errors |
| DuckDB (embedded) | full-data analytics over on-disk files | SQL error → retry node; load error → 422 on ingest |
| SQLite (embedded) | metadata, history, cost | fatal for the request; surfaced as 5xx |
| Local filesystem | uploaded files, DuckDB db, audit log | ingest 400/422; audit failures non-fatal |

## Stack

> Chosen at intake — do not re-litigate. Generic every-project rules (model-naming, DB driver, dev port, real-key tests) live in `harness/patterns/tech-stack.md`.

- **Language:** Python 3.12 (skeleton runs on 3.11+).
- **Agent framework:** LangGraph (`langgraph>=0.1`) — plan→execute→retry→answer graph. See [agent.md](agent.md).
- **LLM provider + model:** Google Gemini via `google-genai`. Default model **`gemini-2.5-flash`** (cheap/fast tier — cost-conscious user), set via `AGENT_LLM_MODEL`. Provider auto-detected from `AGENT_GEMINI_API_KEY`. Never requires an Anthropic key.
- **Backend:** FastAPI + Uvicorn, single origin on port **8001**. Run: `uv run python -m src`.
- **Analytics engine:** DuckDB (`duckdb`) over an on-disk database `data/analytics.duckdb` — one table per dataset. Handles millions of rows via streaming; SQL is inspectable and recorded.
- **Metadata database + ORM:** SQLite (`AGENT_DATABASE_URL=sqlite:///./data/agent.db`) via SQLAlchemy 2.0 + Alembic. This is a deliberately local single-user tool, so SQLite is correct for metadata; DuckDB is the analytics engine.
- **Frontend:** Next.js 15 (`output: 'export'`, `basePath: '/app'`, `trailingSlash: true`) + React 19 + Tailwind v4, served by FastAPI at `/app`. Charts (Phase 2) via Recharts.
- **Dependency management:** uv + `pyproject.toml` (backend); pnpm (frontend).
- **Import convention (match the existing skeleton):** bare module imports enabled by `pythonpath=["src"]` and `alembic/env.py`'s `sys.path` insert — e.g. `from graph.nodes import ...`, `from db.session import ...`, `from analytics.duckdb_engine import ...`. **Not** `from src.…`.

| Key library | Version | Purpose |
|-------------|---------|---------|
| fastapi / uvicorn | ≥0.115 / ≥0.30 | HTTP API + server |
| langgraph | ≥0.1 | agent graph |
| google-genai | ≥2.9 | Gemini client (already present) |
| duckdb | ≥1.1 | on-disk analytics engine (**add**) |
| pandas | ≥2.2 | Excel → DuckDB load helper (**add**) |
| openpyxl | ≥3.1 | `.xlsx` reader (**add**) |
| sqlalchemy / alembic | ≥2.0 / ≥1.13 | metadata ORM + migrations |
| structlog | ≥24.1 | structured logging + audit |
| next / react / recharts | 15.x / 19.x / (P2) | UI + charts |
| @playwright/test | latest | E2E smoke (frontend) |

**Avoid:** loading full datasets into pandas/Python memory for analysis (DuckDB does the work — pandas is used only to bridge Excel sheets into DuckDB); sending raw rows to the LLM (only profiles/stats/small samples); SQLite as the analytics engine (DuckDB owns analytics); any Anthropic dependency at runtime (Gemini only).

## Deployment Model

Long-running local service. Build the frontend once (`cd frontend && pnpm build` → `frontend/out/`), then `uv run python -m src` serves API + UI on `http://localhost:8001/app/`. DuckDB, SQLite, uploads, and the audit log all live under `data/`. No external services beyond the Gemini API.

## Observability

Wired from Phase 1: structlog JSON logs to stdout (one structured line per node with `run_id`, latency, and — Phase 2 — token counts); a per-query audit line appended to `data/audit/audit.log`; run outcome + recorded SQL persisted to the `runs` table. LangSmith tracing is optional and off by default (kept cheap); enable via `LANGCHAIN_TRACING_V2=true` + `LANGCHAIN_API_KEY` if desired.
