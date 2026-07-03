# Capability: Run History, Recorded Code, Cost & Live Progress

_Phase 2. Wires the Phase-1 "cost meter", "live progress + timer", "recorded code viewer", and "history" stubs into real functionality._

## What It Does
Records every analysis run (question, plan, SQL, answer, tokens, cost, duration), exposes a retrievable history, surfaces the exact analysis code on demand, tracks tokens-per-query plus a running daily total, and streams live progress steps with an elapsed timer while a query runs.

## Inputs
| Input | Type | Source | Required |
|-------|------|--------|----------|
| run_id | string | `GET /runs/{id}` | yes (detail view) |
| — | — | live progress derives from node transitions | — |

## Outputs
| Output | Type | Destination |
|--------|------|-------------|
| run detail | JSON (question, plan, sql, answer, result, tokens_in/out, cost_usd, duration_ms, attempts, status) | `GET /runs/{id}` |
| run history list | JSON list (newest first) | `GET /runs` |
| daily cost | JSON (`{date, query_count, tokens_in, tokens_out, cost_usd}`) | `GET /cost/daily` + `daily_cost` table |
| progress events | step labels + elapsed ms ("Planning…", "Running query…", "Building chart…") | streamed via `GET /ask/stream` (SSE) or polled `GET /runs/{id}` |

## External Calls
| System | Operation | On Failure |
|--------|-----------|------------|
| Gemini usage metadata | read prompt/candidate token counts from each response | if absent, estimate from char count and flag as estimated |
| SQLite | upsert `daily_cost` per run; insert audit line | log + continue (cost tracking is non-fatal) |
| Audit log file | append one line per query+answer to `data/audit/audit.log` | log + continue |

## Business Rules
- Token/cost is computed per Gemini call and summed per run; `cost_usd` uses configurable per-1k-token rates (`AGENT_GEMINI_INPUT_RATE`, `AGENT_GEMINI_OUTPUT_RATE`).
- The daily total is keyed by local date and incremented atomically per run.
- The recorded SQL is stored but **not shown inline by default** — the UI reveals it behind a "View analysis code" control.
- Every query + answer is appended to an audit log file AND stored in `runs` (production-trust / auditability).
- Progress steps are derived from real graph-node transitions, not faked timings.

## Success Criteria
- [ ] `GET /runs/{id}` returns the recorded SQL that reproduces the answer when run against DuckDB.
- [ ] `GET /cost/daily` reflects the sum of the day's runs; a second query increases `query_count` and `tokens_in`.
- [ ] The audit log file gains exactly one line per completed ask.
- [ ] During a live ask, the UI shows ordered progress steps and an elapsed timer that advances, then settles on the answer.
