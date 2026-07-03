# API

FastAPI, single origin on port **8001** (`src/api/`). JSON responses use the skeleton envelope `{"data": ..., "error": null}` (`api/_common.py:ok`); errors raise `api_error(code, message, status)`. The frontend fetches same-origin (no CORS). Endpoints are marked by the phase in which they become **real**; before that, the UI shows a labelled stub and does not call them.

---

## API Style

REST + JSON, plus one Server-Sent-Events stream (`GET /ask/stream`, Phase 2) for live progress. No external authentication — the app is a local single-user tool bound to localhost.

## Endpoints / Commands

### Phase 1 — REAL

#### `POST /datasets` — upload & profile
Multipart upload (`file`, optional `name`). Ingests one CSV or single-sheet Excel into DuckDB and profiles it.
- **200** → `{ dataset_id, name, row_count, column_count, columns: [{name,type,null_count,min,max}], sample_rows, extra_sheets_present }`
- **400** `BAD_UPLOAD` (missing/oversized) · **422** `UNPARSEABLE` (no orphan table left)

#### `GET /datasets/{id}` — profile
- **200** → the stored profile (as above) · **404** `NOT_FOUND`

#### `POST /ask` — run the analysis loop
Body `{ dataset_id, question }` (`session_id` accepted, ignored until P3). Invokes the LangGraph agent synchronously.
```json
{ "dataset_id": "uuid", "question": "What is the total revenue?" }
```
- **200** → `{ run_id, status, answer, sql, plan, result: {columns, rows}, attempts }`
  - `status="failed"` still returns **200** with an honest "here's what I tried" `answer` + `error` — never a fabricated number.
- **404** `NOT_FOUND` (unknown dataset)

#### `GET /runs/{id}` — run detail (incl. recorded code)
- **200** → `{ run_id, status, question, plan, sql, answer, result, attempts, created_at }` · **404**

#### `GET /health` — existing skeleton health check (real).

> **Skeleton note:** the existing `POST /runs` (transform slot) is **replaced** by `POST /ask` in Phase 1; `GET /runs/{id}` is extended to return the analysis fields.

### Phase 2 — becomes REAL (stub/absent in P1)

| Method / Path | Purpose |
|---------------|---------|
| `GET /ask/stream` (SSE) | live progress steps + elapsed timer for an ask |
| `GET /runs` | run history list (newest first) |
| `GET /cost/daily` | today's tokens/cost + query count |
| `GET /runs/{id}/export.csv` | stream the run's full result as CSV |
| `GET /datasets/{id}/quality` | data-quality report (nulls/dupes/outliers) |
| `POST /datasets/{id}/derive` | save a query result as a derived dataset |

`POST /ask` response gains `chart_spec`, `tokens_in/out`, `cost_usd`, `duration_ms`.

### Phase 3 — becomes REAL

| Method / Path | Purpose |
|---------------|---------|
| `POST /sessions` · `GET /sessions` · `GET /sessions/{id}` | create/list/open sessions with turn history |
| `POST /ask` (extended) | accepts `session_id`, `dataset_ids[]`, `deep_dive`; multi-turn context |
| `POST /ask/clarify` | resume a paused (clarification) run with an answer |
| `GET /library` · `GET /library/{id}` | browse datasets (uploads + derived) |
| `POST /library/{id}/attach` | attach a dataset to a session |
| `DELETE /datasets/{id}` | delete dataset (drop DuckDB table + files) |
| `GET /datasets/{id}/pii` · `PUT /datasets/{id}/pii` | PII report + mask overrides |

## Error cases

| Code | Status | Condition |
|------|--------|-----------|
| `NOT_FOUND` | 404 | unknown dataset/run/session |
| `BAD_UPLOAD` | 400 | missing/oversized/invalid upload |
| `UNPARSEABLE` | 422 | file could not be loaded into DuckDB |
| `LLM_ERROR` | 200 (in body) | agent failed; `status=failed` + honest message |
| `INTERNAL` | 500 | unexpected server error |

## Authentication

None — localhost single-user tool. Not exposed to a network; no auth layer in scope.
