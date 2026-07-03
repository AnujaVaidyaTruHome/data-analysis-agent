# Agent

The analysis loop is a **LangGraph** graph. It composes three patterns from [`harness/patterns/agentic-ai.md`](../harness/patterns/agentic-ai.md): **Planning (#6)** (plan a strategy before acting), **LLM-Generated Code Execution (#22)** (the LLM writes DuckDB SQL, the system runs it — never a rigid op-list), and **Exception Handling & Recovery (#12)** (a bounded SQL-repair retry loop). It is the ReAct floor with an explicit plan step — the minimal real agent for open-ended questions over data.

---

## Agent Architecture Pattern

| Pattern | Use when |
|---------|----------|
| **Graph (LangGraph)** | Multi-step pipeline with conditional edges + a retry loop — **chosen** |

**Chosen:** Graph (LangGraph) — the flow branches (SQL error → repair → re-execute; fatal → error) and has a bounded loop, so a graph with conditional edges is the right fit over a single linear chain. Phase-3 features (clarification gate, deep-dive, PII masking, multi-turn memory) attach as additional nodes/edges without restructuring the core.

---

## LLM Provider & Model

| Agent / Node | Provider | Model ID | Rationale |
|-------------|----------|----------|-----------|
| `plan_and_generate_sql` | Google Gemini | `gemini-2.5-flash` (`AGENT_LLM_MODEL`) | one cheap call returns `{plan, sql}` JSON; flash is fast + low-cost |
| `retry_sql` | Google Gemini | `gemini-2.5-flash` | cheap SQL repair from the DuckDB error |
| `summarize_answer` | Google Gemini | `gemini-2.5-flash` | turns the small result preview into prose |

**Fallback behaviour:** transient Gemini errors (timeout / 429 / 5xx) retry with exponential backoff (bounded); on exhaustion or a 404 (bad model name) the node sets `state["error"]` and routes to `handle_error`, which persists an honest failure. Tests call the real Gemini API with `AGENT_GEMINI_API_KEY` from `.env` — no stub on the tested path.

**Prompt strategy:** system prompt per node loaded from `src/prompts/*.md`. `plan_and_generate_sql` uses **structured JSON output** (`{"plan": str, "sql": str}`) parsed and schema-validated; a guardrail rejects any SQL that is not a single read-only `SELECT`/`WITH`. The LLM receives only the dataset profile (columns, types, stats) + small samples — never full raw rows.

---

## Tools & Tool Calling

The "tool" is DuckDB SQL execution, invoked deterministically by the `execute_sql` node (not via LLM function-calling — the LLM emits SQL as structured text, the node runs it). This is the LLM-Generated Code Execution pattern.

| Tool name | Description | Inputs | Output | Side-effects |
|-----------|-------------|--------|--------|--------------|
| `duckdb_execute` | Run a read-only SQL query over the dataset's on-disk table | `sql: str`, `table_name` | rows + columns (capped preview) | reads DuckDB; none |
| `duckdb_profile` | Column/type/stat profile of a table | `table_name` | profile JSON | reads DuckDB |
| `duckdb_export` (P2) | Stream a query result to CSV | `sql`, path | CSV file | writes file |

**Tool selection strategy:** fixed pipeline order — profile, then execute the LLM-generated SQL. No LLM tool-routing in Phase 1.

**Tool failure handling:** a DuckDB execution error routes to `retry_sql` (LLM repairs the SQL) up to `AGENT_SQL_MAX_ATTEMPTS` (default 3) total attempts; then `handle_error`.

---

## Agent State

Extends the existing `src/graph/state.py` `AgentState` TypedDict (`total=False`). Phase-1 fields are populated on the real path; later-phase fields are declared but only populated when their node is active.

```python
class AgentState(TypedDict, total=False):
    # Identity
    run_id: str                     # set by runner at init
    dataset_id: str                 # input: which dataset to query
    dataset_ids: list               # Phase 3: all datasets in scope (multi-file JOIN)
    table_names: list               # Phase 3: resolved DuckDB tables for dataset_ids
    session_id: str | None          # Phase 3: session grouping

    # Input
    question: str                   # input: the user's plain-English question
    deep_dive: bool                 # Phase 3: multi-angle mode
    skip_clarify: bool              # Phase 3: bypass the clarify gate on resume

    # Pipeline data (populated progressively by nodes)
    table_name: str                 # profile_dataset: DuckDB table for this dataset
    schema_summary: str             # profile_dataset: columns/types/stats + (P3-masked) samples
    history_context: str            # Phase 3: compacted prior-turn summaries
    plan: str                       # plan_and_generate_sql
    sql: str                        # plan_and_generate_sql / retry_sql (recorded)
    attempts: int                   # execute_sql: retry counter (starts 0)
    result_columns: list            # execute_sql
    result_rows: list               # execute_sql (capped to preview)
    last_sql_error: str | None      # execute_sql -> retry_sql

    # Output
    answer: str                     # summarize_answer
    chart_spec: dict | None         # Phase 2: rule-based chart selection
    assumptions: list               # Phase 3: flagged best-guess assumptions
    needs_clarification: dict | None # Phase 3: clarification-gate pause payload

    # Cost / observability (Phase 2)
    tokens_in: int
    tokens_out: int
    cost_usd: float

    # Control
    status: str                     # "completed" | "failed"
    error: str | None               # set by any node on fatal failure
```

---

## Nodes / Steps

### `profile_dataset` — REAL in Phase 1
**Reads:** `dataset_id`. **Writes:** `table_name`, `schema_summary`.
**LLM call:** no. **External:** DuckDB (`DESCRIBE`, `COUNT`, null/min/max aggregates), SQLite (`datasets` row). On failure → set `error`.
**Behaviour:** loads the dataset's DuckDB table name and builds a compact schema summary (columns, types, row count, null counts, 5-row sample). In Phase 3 the sample is PII-masked by `mask_pii` before this leaves the machine.

### `plan_and_generate_sql` — REAL in Phase 1
**Reads:** `question`, `schema_summary`, `history_context`. **Writes:** `plan`, `sql`.
**LLM call:** yes — 1 Gemini call, structured JSON `{plan, sql}`. **On failure:** retry/backoff then set `error`.
**Behaviour:** produces a short strategy AND a single read-only DuckDB SQL query. Output is schema-validated; SQL passes the read-only guardrail before proceeding.

### `execute_sql` — REAL in Phase 1
**Reads:** `sql`, `table_name`, `attempts`. **Writes:** `result_columns`, `result_rows`, `attempts`, `last_sql_error`.
**LLM call:** no. **External:** DuckDB execute over full data. On SQL error → increment `attempts`, set `last_sql_error`, route to `retry_sql`.
**Behaviour:** runs the query in DuckDB, caps the returned preview to `AGENT_RESULT_PREVIEW_ROWS`. Aggregates run over the full dataset — no sampling.

### `retry_sql` — REAL in Phase 1
**Reads:** `sql`, `last_sql_error`, `schema_summary`. **Writes:** `sql`.
**LLM call:** yes — 1 Gemini call to repair the SQL from the error. **Behaviour:** regenerates a corrected query, then routes back to `execute_sql`. Bounded by `attempts`.

### `summarize_answer` — REAL in Phase 1
**Reads:** `question`, `plan`, `sql`, `result_columns`, `result_rows`. **Writes:** `answer`, (P2) `chart_spec`, `tokens_in/out`, `cost_usd`.
**LLM call:** yes — 1 Gemini call → plain-English answer from the small result preview. On failure → set `error`.

### `finalize` — REAL in Phase 1
**Reads:** all output fields. **Writes:** `status="completed"`.
**Behaviour:** the runner persists the `runs` row (question, plan, recorded sql, answer, result preview, and P2 tokens/cost) and appends the audit line.

### `handle_error` — REAL in Phase 1
**Reads:** `error`, `sql`, `last_sql_error`, `run_id`. **Writes:** `status="failed"`, `answer` = honest "here's what I tried".
**Behaviour:** persists the failed run with what was attempted; never fabricates a result.

### Later-phase nodes (STUBBED / added in their phase)
- `mask_pii` (P3) — sits **between** `profile_dataset` and `plan_and_generate_sql`, before any sample reaches the LLM boundary.
- `clarify_gate` (P3) — after `plan_and_generate_sql`; LangGraph `interrupt` when ambiguous/expensive, resumable via checkpoint.
- `deep_dive` (P3) — alternative branch running bounded multi-angle sub-analyses.
- `build_chart` (P2) — rule-based; folded into `summarize_answer` or a small dedicated node.

---

## Graph / Flow Topology

```
START
  │
  ▼
profile_dataset ──(error)──────────────► handle_error ──► END
  │
  ▼
[mask_pii]  (P3, no-op passthrough in P1)
  │
  ▼
plan_and_generate_sql ──(error)────────► handle_error
  │
  ▼
[clarify_gate]  (P3, passthrough in P1) ──(needs_clarification)──► END(paused)
  │
  ▼
execute_sql ──(sql_error & attempts<MAX)──► retry_sql ──► execute_sql   (loop)
  │   │
  │   └──(sql_error & attempts>=MAX)──────► handle_error
  ▼ (ok)
summarize_answer ──(error)─────────────► handle_error
  │
  ▼
finalize ──► END
```

**Conditional edges:**

| Source node | Condition | Target |
|-------------|-----------|--------|
| `profile_dataset` | `state.error` set | `handle_error` |
| `profile_dataset` | else | `plan_and_generate_sql` (via `mask_pii` in P3) |
| `plan_and_generate_sql` | `state.error` set | `handle_error` |
| `plan_and_generate_sql` | else | `execute_sql` (via `clarify_gate` in P3) |
| `execute_sql` | `last_sql_error` and `attempts < MAX` | `retry_sql` |
| `execute_sql` | `last_sql_error` and `attempts >= MAX` | `handle_error` |
| `execute_sql` | success | `summarize_answer` |
| `summarize_answer` | `state.error` set | `handle_error` |
| `summarize_answer` | else | `finalize` |

---

## Memory & Context

| Scope | Mechanism | What is stored |
|-------|-----------|----------------|
| **Within a run** | LangGraph state | all in-progress fields above |
| **Across runs** | SQLite `runs` table | recorded SQL, plan, answer, tokens/cost, status |
| **Conversation** | SQLite `sessions`+`messages` (**Phase 3**) | prior turns; compacted into `history_context` (last `AGENT_HISTORY_TURNS`) at plan time |

**Context-window management:** the LLM only ever sees the compact schema summary + small samples + (P3) a bounded turn-history summary — never full result sets or raw rows. Cost stays low by design.

> **Phase 1 is single-turn** (one question → one answer); conversational memory is a Phase-3 capability ([persistent-sessions](capabilities/persistent-sessions.md)) because the smallest first-time-right win is upload→ask→answer and follow-ups require session persistence.

---

## Human-in-the-Loop Checkpoints

| Checkpoint | What is shown | Expected action | Default |
|------------|---------------|-----------------|---------|
| `clarify_gate` (**Phase 3**) | a specific clarifying question + why | user answers → run resumes from plan | if ignored, best-guess with flagged assumptions |

Implemented with LangGraph `interrupt` + a `SqliteSaver` checkpointer (added in Phase 3); Phase 1 compiles without a checkpointer.

---

## Error Handling & Recovery

**Node-level:** each node wraps its body in try/except; fatal errors set `state["error"]` and route to `handle_error`.

**Graph-level (`handle_error`):** reads `error`/`sql`/`last_sql_error`/`run_id`; the runner sets run status → `failed`, stores `error_message` and an honest "here's what I tried" answer; logs with `run_id`; terminates.

**Resume / retry:** SQL failures self-heal via the `retry_sql` loop (bounded). Paused clarification runs (P3) resume from checkpoint.

**Partial failure:** cost/audit-log write failures are non-fatal (logged, run still completes). A failed answer never fabricates numbers.

---

## Observability

| Signal | What | Where |
|--------|------|-------|
| **Trace** | one structured log line per node with `run_id` + latency | structlog → stdout |
| **LLM calls** | model, prompt/candidate tokens, latency (Phase 2 cost) | structlog + `runs` row |
| **Tool calls** | SQL executed, success/error, attempts | structlog + `runs.sql` |
| **Run outcome** | status, duration, error, recorded SQL | SQLite `runs` + `data/audit/audit.log` |

LangSmith tracing is opt-in (env), off by default to keep it cheap.

---

## Concurrency Model

- **Run isolation:** each ask creates its own `run_id`; state is scoped per run. Single-user local tool — no cross-run contention expected.
- **Parallel nodes within a run:** none in Phase 1 (linear + retry loop). Deep-dive (P3) may fan out bounded sub-queries.
- **Checkpointing:** none in Phase 1; `SqliteSaver` added in Phase 3 for the clarification interrupt.

---

## Graph Assembly (`src/graph/agent.py`)

```python
from langgraph.graph import StateGraph, END
from graph.state import AgentState
from graph.nodes import (
    profile_dataset, plan_and_generate_sql, execute_sql,
    retry_sql, summarize_answer, finalize, handle_error,
)
from graph.mask_pii import mask_pii          # P3
from graph.clarify import clarify_gate       # P3
from graph.deep_dive import deep_dive        # P3
from graph.edges import (
    after_profile, after_mask, after_plan, after_clarify,
    after_execute, after_summarize,
)
from graph.checkpoint import get_checkpointer  # P3

def _build_graph():
    g = StateGraph(AgentState)
    g.add_node("profile_dataset", profile_dataset)
    g.add_node("mask_pii", mask_pii)                    # P3
    g.add_node("plan_and_generate_sql", plan_and_generate_sql)
    g.add_node("clarify_gate", clarify_gate)           # P3
    g.add_node("execute_sql", execute_sql)
    g.add_node("retry_sql", retry_sql)
    g.add_node("summarize_answer", summarize_answer)
    g.add_node("deep_dive", deep_dive)                 # P3
    g.add_node("finalize", finalize)
    g.add_node("handle_error", handle_error)

    g.set_entry_point("profile_dataset")
    g.add_conditional_edges("profile_dataset", after_profile,
        {"mask_pii": "mask_pii", "handle_error": "handle_error"})
    g.add_conditional_edges("mask_pii", after_mask,
        {"plan_and_generate_sql": "plan_and_generate_sql", "handle_error": "handle_error"})
    g.add_conditional_edges("plan_and_generate_sql", after_plan,
        {"clarify_gate": "clarify_gate", "handle_error": "handle_error"})
    g.add_conditional_edges("clarify_gate", after_clarify,
        {"execute_sql": "execute_sql", "end": END, "handle_error": "handle_error"})
    g.add_conditional_edges("execute_sql", after_execute,
        {"summarize_answer": "summarize_answer", "retry_sql": "retry_sql", "handle_error": "handle_error"})
    g.add_edge("retry_sql", "execute_sql")
    g.add_conditional_edges("summarize_answer", after_summarize,
        {"finalize": "finalize", "deep_dive": "deep_dive", "handle_error": "handle_error"})
    g.add_edge("deep_dive", "finalize")
    g.add_edge("finalize", END)
    g.add_edge("handle_error", END)
    # Compiled WITH the SqliteSaver so per-run state survives a process restart (P3).
    return g.compile(checkpointer=get_checkpointer())

agentic_ai = _build_graph()
```
