# Capability: Conversational Analysis (Plan → Execute → Answer)

_Active in Phase 1 as a single-turn ask over one dataset. Multi-turn follow-ups and cross-day memory are added in Phase 3 — see [persistent-sessions](persistent-sessions.md)._

## What It Does
Takes a plain-English question about an ingested dataset, has the LLM plan an analysis strategy and generate a DuckDB SQL query, executes that query over the on-disk data (retrying once if the SQL errors), then returns a plain-English answer. The exact analysis SQL is recorded for later retrieval.

## Inputs
| Input | Type | Source | Required |
|-------|------|--------|----------|
| dataset_id | string | `POST /ask` body | yes |
| question | string | `POST /ask` body | yes |
| session_id | string | `POST /ask` body | no (Phase 3) |

## Outputs
| Output | Type | Destination |
|--------|------|-------------|
| answer | string (plain English) | HTTP response + `runs.answer` |
| recorded SQL | string | `runs.sql` (retrievable, not shown inline by default) |
| plan | string | `runs.plan` |
| result preview | JSON (columns + up to `AGENT_RESULT_PREVIEW_ROWS` rows) | HTTP response + `runs.result_json` |
| run_id, status | string | HTTP response + `runs` row |

## External Calls
| System | Operation | On Failure |
|--------|-----------|------------|
| Gemini | 1 call: `{plan, sql}` from question + profile; 1 call: answer from result preview | set `error`, route to error node, persist what was tried |
| Gemini | on SQL error, 1 retry call: fixed SQL from the DuckDB error message | after `AGENT_SQL_MAX_ATTEMPTS` (default 3) attempts, fail with "here's what I tried" |
| DuckDB | execute generated SQL over the on-disk table | route to retry node with the error text |

## Business Rules
- Cost-conscious: at most **2 Gemini calls** on the happy path (plan+SQL combined into one call, then answer), plus at most 1 retry call. Model is the cheap Gemini flash tier by default.
- The LLM sees only the profile (column names, types, stats) and small samples — never the full raw table. Aggregate results returned to the LLM are capped to `AGENT_RESULT_PREVIEW_ROWS` (default 50).
- Generated SQL is validated as a single read-only `SELECT`/`WITH` statement before execution — no `INSERT`/`UPDATE`/`DELETE`/`ATTACH`/`COPY` (guardrail).
- Queries run over the full dataset in DuckDB; answers are never computed from a Python-side sample.
- Every ask writes exactly one `runs` row with plan, sql, answer, status, and (Phase 2) token/cost fields.
- When the loop exhausts retries, the answer states what was attempted and the last DuckDB error, rather than fabricating a result.

## Success Criteria
- [ ] Asking "What is the total revenue?" over a 500k-row fixture returns the exact full-data sum (matches a known ground-truth value), proving full-data execution, not a sample.
- [ ] The response includes a plain-English answer AND a retrievable `runs.sql` that, run directly against DuckDB, reproduces the result.
- [ ] A question that first yields invalid SQL (e.g. wrong column name) is recovered by the retry node and still answered.
- [ ] A genuinely unanswerable question ends with status `failed` and an honest "here's what I tried" message — never a hallucinated number.
- [ ] Happy-path asks make no more than 2 Gemini calls (asserted via the recorded token/call count).
