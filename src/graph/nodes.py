"""LangGraph nodes for the data-analysis agent.

Each node wraps its body so a fatal error is captured on ``state["error"]``
(routed to ``handle_error`` by the edges) and one structured trace line with the
``run_id`` + latency is emitted per node. LLM calls run for real against Gemini.
"""

from __future__ import annotations

import json
import re
import time
from functools import wraps
from pathlib import Path

from analytics import duckdb_engine
from config.settings import get_settings
from graph.chart import select_chart
from graph.state import AgentState
from llm.client import LLMClient
from observability.events import get_logger

_PROMPTS = Path(__file__).parent.parent / "prompts"
_log = get_logger("graph")


def _load_prompt(name: str) -> str:
    return (_PROMPTS / name).read_text(encoding="utf-8").strip()


def _node(fn):
    """Wrap a node: time it, emit one trace line, capture fatal errors."""

    @wraps(fn)
    def wrapper(state: AgentState) -> dict:
        start = time.perf_counter()
        run_id = state.get("run_id")
        try:
            result = fn(state) or {}
        except Exception as exc:  # noqa: BLE001 — fatal → route to handle_error
            _log.error(
                "node.error", node=fn.__name__, run_id=run_id, error=str(exc)
            )
            return {"error": str(exc)}
        latency_ms = round((time.perf_counter() - start) * 1000, 1)
        _log.info(
            "node",
            node=fn.__name__,
            run_id=run_id,
            latency_ms=latency_ms,
            error=result.get("error"),
        )
        return result

    return wrapper


def _token_delta(state: AgentState, usage: dict) -> dict:
    """Accumulate this call's usage onto the running per-run token totals."""
    return {
        "tokens_in": int(state.get("tokens_in", 0) or 0) + int(usage.get("tokens_in", 0) or 0),
        "tokens_out": int(state.get("tokens_out", 0) or 0) + int(usage.get("tokens_out", 0) or 0),
    }


def _clean_number(value: object) -> object:
    """Round float tails so the model never sees ``7999.999999999999``.

    Whole-valued floats collapse to int; other floats round to 2 decimals.
    Non-numeric values pass through untouched. Does NOT touch stored results —
    only what is shown to / spoken by the model.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        rounded = round(value, 2)
        if rounded == int(rounded):
            return int(rounded)
        return rounded
    return value


def _clean_preview_rows(rows: list) -> list:
    cleaned = []
    for row in rows or []:
        try:
            cleaned.append([_clean_number(cell) for cell in row])
        except TypeError:
            cleaned.append(row)
    return cleaned


_FENCE = re.compile(r"^```(?:json|sql)?\s*|\s*```$", re.IGNORECASE)


def _extract_json(text: str) -> dict:
    """Parse a JSON object from an LLM response, tolerating ``` fences/prose."""
    cleaned = text.strip()
    cleaned = _FENCE.sub("", cleaned).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    # Fall back: grab the outermost {...} block.
    first = cleaned.find("{")
    last = cleaned.rfind("}")
    if first != -1 and last != -1 and last > first:
        return json.loads(cleaned[first : last + 1])
    raise ValueError("LLM did not return valid JSON")


# --------------------------------------------------------------------------- #
# Nodes
# --------------------------------------------------------------------------- #


@_node
def profile_dataset(state: AgentState) -> dict:
    """Resolve DuckDB table(s) for the dataset(s) in scope and build the summary.

    Supports one dataset (Phase 1/2) or several (Phase 3 multi-file JOIN). The
    primary ``table_name`` is the first in scope; ``table_names`` lists all.
    """
    from db.models import Dataset
    from db.session import create_db_session

    # dataset_ids (P3) supersedes/extends the single dataset_id; keep them ordered
    # and de-duplicated, primary first.
    ids: list[str] = []
    for candidate in [state.get("dataset_id")] + list(state.get("dataset_ids") or []):
        if candidate and candidate not in ids:
            ids.append(candidate)
    if not ids:
        return {"error": "No dataset_id provided"}

    table_names: list[str] = []
    with create_db_session() as session:
        for ds_id in ids:
            dataset = session.get(Dataset, ds_id)
            if dataset is None:
                return {"error": f"Dataset {ds_id} not found"}
            table_names.append(dataset.table_name)

    # schema_summary is built on the PRIMARY table so mask_pii can redact it; the
    # planner rebuilds a multi-table summary when more than one table is in scope.
    schema_summary = duckdb_engine.schema_summary(table_names[0])
    return {
        "table_name": table_names[0],
        "table_names": table_names,
        "schema_summary": schema_summary,
    }


@_node
def plan_and_generate_sql(state: AgentState) -> dict:
    """One Gemini call → structured ``{plan, sql}``; guardrail the SQL."""
    system = _load_prompt("plan_sql.md")

    # Multi-file scope: rebuild the schema so the LLM can JOIN across tables.
    # The rebuilt summary MUST be PII-masked per-table (the single-table summary
    # was already masked by the mask_pii boundary node) so a JOIN never leaks raw
    # PII sample values into the prompt.
    table_names = state.get("table_names") or []
    if len(table_names) > 1:
        # Reconstruct the ordered dataset_id -> table_name scope exactly as
        # profile_dataset built it, so each table is masked with its own pii_json.
        ids: list[str] = []
        for candidate in [state.get("dataset_id")] + list(state.get("dataset_ids") or []):
            if candidate and candidate not in ids:
                ids.append(candidate)
        from graph.mask_pii import masked_multi_table_summary

        scope = list(zip(ids, table_names))
        schema = masked_multi_table_summary(scope)
    else:
        schema = state.get("schema_summary", "")

    # Prepend compacted prior-turn context so follow-ups ("break that down by
    # month") resolve against earlier turns.
    history = (state.get("history_context") or "").strip()
    history_block = f"{history}\n\n" if history else ""

    prompt = (
        f"{history_block}"
        f"Dataset schema:\n{schema}\n\n"
        f"Question: {state.get('question', '')}\n\n"
        'Respond with ONLY a JSON object: {"plan": "...", "sql": "..."}'
    )
    raw, usage = LLMClient().call_model_usage(prompt, system=system)
    tokens = _token_delta(state, usage)
    parsed = _extract_json(raw)

    plan = parsed.get("plan")
    sql = parsed.get("sql")
    if not isinstance(plan, str) or not isinstance(sql, str) or not sql.strip():
        return {"error": "LLM plan/sql output failed schema validation", **tokens}
    if not duckdb_engine.is_read_only_select(sql):
        return {
            "plan": plan,
            "sql": sql,
            "error": "Generated SQL is not a single read-only SELECT/WITH query",
            **tokens,
        }
    return {"plan": plan, "sql": sql, **tokens}


@_node
def execute_sql(state: AgentState) -> dict:
    """Run the SQL over the full dataset in DuckDB; on error route to retry."""
    sql = state.get("sql", "")
    table_name = state.get("table_name")
    try:
        result = duckdb_engine.execute_read_only(sql, table_name)
    except Exception as exc:  # noqa: BLE001 — recoverable via retry_sql loop
        return {
            "attempts": state.get("attempts", 0) + 1,
            "last_sql_error": str(exc),
        }
    return {
        "result_columns": result["columns"],
        "result_rows": result["rows"],
        "last_sql_error": None,
    }


@_node
def retry_sql(state: AgentState) -> dict:
    """One Gemini call to repair the SQL from the DuckDB error, then re-execute."""
    system = _load_prompt("retry_sql.md")
    prompt = (
        f"Dataset schema:\n{state.get('schema_summary', '')}\n\n"
        f"Question: {state.get('question', '')}\n\n"
        f"Previous SQL:\n{state.get('sql', '')}\n\n"
        f"DuckDB error:\n{state.get('last_sql_error', '')}\n\n"
        'Respond with ONLY a JSON object: {"sql": "..."}'
    )
    raw, usage = LLMClient().call_model_usage(prompt, system=system)
    tokens = _token_delta(state, usage)
    try:
        parsed = _extract_json(raw)
        sql = parsed.get("sql")
    except ValueError:
        sql = None
    if not isinstance(sql, str) or not sql.strip():
        # Could not repair — keep the failing SQL; execute_sql will fail again and
        # the bounded attempts counter will eventually route to handle_error.
        return {"last_sql_error": state.get("last_sql_error"), **tokens}
    if not duckdb_engine.is_read_only_select(sql):
        return {
            "sql": sql,
            "last_sql_error": "Repaired SQL is not a single read-only SELECT/WITH query",
            **tokens,
        }
    return {"sql": sql, **tokens}


@_node
def summarize_answer(state: AgentState) -> dict:
    """One Gemini call → plain-English answer grounded in the result preview."""
    system = _load_prompt("summarize.md")
    columns = state.get("result_columns", []) or []
    rows = state.get("result_rows", []) or []
    # Clean float tails ONLY for what the model sees — stored result is untouched.
    preview = {
        "columns": columns,
        "rows": _clean_preview_rows(rows),
    }
    prompt = (
        f"Question: {state.get('question', '')}\n\n"
        f"Analysis plan: {state.get('plan', '')}\n\n"
        f"SQL executed:\n{state.get('sql', '')}\n\n"
        f"Query result (JSON):\n{json.dumps(preview)}\n\n"
        "Write a concise plain-English answer. Only use numbers present in the "
        "result above; never invent figures. Format numbers cleanly with "
        "thousands separators and at most 2 decimals."
    )
    answer, usage = LLMClient().call_model_usage(prompt, system=system)
    tokens = _token_delta(state, usage)
    chart_spec = select_chart(state.get("question", ""), columns, rows)
    if not answer or not answer.strip():
        return {"error": "LLM returned an empty answer", **tokens}
    return {"answer": answer.strip(), "chart_spec": chart_spec, **tokens}


@_node
def finalize(state: AgentState) -> dict:
    return {"status": "completed"}


@_node
def handle_error(state: AgentState) -> dict:
    """Persist an honest 'here's what I tried' answer — never a fabricated number."""
    parts: list[str] = [
        "I couldn't produce a reliable answer to your question."
    ]
    if state.get("plan"):
        parts.append(f"Planned approach: {state['plan']}")
    if state.get("sql"):
        parts.append(f"SQL I attempted: {state['sql']}")
    if state.get("last_sql_error"):
        parts.append(f"The query failed with: {state['last_sql_error']}")
    elif state.get("error"):
        parts.append(f"What went wrong: {state['error']}")
    parts.append(
        "No result is reported because I will not guess a number without a "
        "successful query."
    )
    return {"status": "failed", "answer": "\n".join(parts)}
