from typing import TypedDict


class AgentState(TypedDict, total=False):
    """State for the data-analysis LangGraph agent.

    Phase-1 fields are populated on the real path; later-phase fields are
    declared but only populated when their node becomes active.
    """

    # Identity
    run_id: str                       # set by runner at init
    dataset_id: str                   # input: primary dataset to query
    dataset_ids: list                 # Phase 3: all datasets in scope (multi-file JOIN)
    table_names: list                 # Phase 3: resolved DuckDB tables for dataset_ids
    session_id: str | None            # Phase 3: session grouping

    # Input
    question: str                     # input: the user's plain-English question
    deep_dive: bool                   # Phase 3: multi-angle mode
    skip_clarify: bool                # Phase 3: bypass the clarify gate on resume

    # Pipeline data (populated progressively by nodes)
    table_name: str                   # profile_dataset: DuckDB table for this dataset
    schema_summary: str               # profile_dataset: columns/types/stats + samples
    history_context: str              # Phase 3: compacted prior-turn summaries
    plan: str                         # plan_and_generate_sql
    sql: str                          # plan_and_generate_sql / retry_sql (recorded)
    attempts: int                     # execute_sql: retry counter (starts 0)
    result_columns: list              # execute_sql
    result_rows: list                 # execute_sql (capped to preview)
    last_sql_error: str | None        # execute_sql -> retry_sql

    # Output
    answer: str                       # summarize_answer / handle_error
    chart_spec: dict | None           # Phase 2: rule-based chart selection
    assumptions: list                 # Phase 3: flagged best-guess assumptions
    needs_clarification: dict | None  # Phase 3: clarification-gate pause payload

    # Cost / observability (Phase 2)
    tokens_in: int
    tokens_out: int
    cost_usd: float

    # Control
    status: str                       # "completed" | "failed"
    error: str | None                 # set by any node on fatal failure
