"""Deep-dive node (Phase 3).

When ``state["deep_dive"]`` is set, runs a BOUNDED multi-angle analysis: the LLM
proposes a handful of complementary sub-analyses (each a single read-only SQL
query), the node executes them over the real data in DuckDB, and a final Gemini
call synthesises a richer, multi-angle answer.

Bounded by ``AGENT_DEEPDIVE_MAX_ANGLES`` (default 4) to keep cost predictable.
No-op-safe when ``deep_dive`` is falsy.

Standard LangGraph node signature: ``deep_dive(state) -> dict``. Meant to run
after the main answer is produced, enriching ``answer`` + ``assumptions``.
"""

from __future__ import annotations

import json
import os
import time
from functools import wraps
from pathlib import Path

from analytics import duckdb_engine
from graph.state import AgentState
from observability.events import get_logger

_log = get_logger("graph")

_DEFAULT_MAX_ANGLES = 4
_PROMPTS = Path(__file__).parent.parent / "prompts"


def _node(fn):
    @wraps(fn)
    def wrapper(state: AgentState) -> dict:
        start = time.perf_counter()
        run_id = state.get("run_id")
        try:
            result = fn(state) or {}
        except Exception as exc:  # noqa: BLE001 — deep-dive failure must not kill the run
            _log.error("node.error", node=fn.__name__, run_id=run_id, error=str(exc))
            return {}
        _log.info(
            "node",
            node=fn.__name__,
            run_id=run_id,
            latency_ms=round((time.perf_counter() - start) * 1000, 1),
        )
        return result

    return wrapper


def _max_angles() -> int:
    raw = os.getenv("AGENT_DEEPDIVE_MAX_ANGLES")
    try:
        value = int(raw) if raw else _DEFAULT_MAX_ANGLES
    except (TypeError, ValueError):
        value = _DEFAULT_MAX_ANGLES
    return max(1, value)


@_node
def deep_dive(state: AgentState) -> dict:
    """Run bounded multi-angle sub-analyses and synthesise an enriched answer."""
    if not state.get("deep_dive"):
        return {}

    from llm.client import LLMClient
    from graph.nodes import _extract_json, _clean_preview_rows

    table_name = state.get("table_name")
    if not table_name:
        return {}

    max_angles = _max_angles()
    system = (_PROMPTS / "deep_dive.md").read_text(encoding="utf-8").strip()

    # 1) Ask for a bounded set of complementary angles, each with read-only SQL.
    plan_prompt = (
        f"Schema:\n{state.get('schema_summary', '')}\n\n"
        f"Original question: {state.get('question', '')}\n\n"
        f"Propose at most {max_angles} DISTINCT complementary sub-analyses that "
        "illuminate the question from different angles (e.g. breakdowns, trends, "
        "extremes, comparisons). Each must be ONE read-only SELECT/WITH query.\n"
        'Respond with ONLY JSON: {"angles": [{"aspect": "...", "sql": "..."}]}'
    )
    raw = LLMClient().call_model(plan_prompt, system=system)
    parsed = _extract_json(raw)
    angles = parsed.get("angles") or []
    if not isinstance(angles, list):
        return {}

    # 2) Execute each angle over the real data (bounded, read-only guarded).
    findings: list[dict] = []
    assumptions = list(state.get("assumptions", []) or [])
    for angle in angles[:max_angles]:
        if not isinstance(angle, dict):
            continue
        aspect = str(angle.get("aspect") or "").strip()
        sql = str(angle.get("sql") or "").strip()
        if not aspect or not sql:
            continue
        if not duckdb_engine.is_read_only_select(sql):
            continue
        try:
            result = duckdb_engine.execute_read_only(sql, table_name)
        except Exception as exc:  # noqa: BLE001 — skip a failing angle, keep the rest
            _log.info("deep_dive.angle_failed", aspect=aspect, error=str(exc))
            continue
        findings.append(
            {
                "aspect": aspect,
                "sql": sql,
                "columns": result["columns"],
                "rows": _clean_preview_rows(result["rows"]),
            }
        )
        assumptions.append(f"Deep-dive angle analysed: {aspect}")

    if not findings:
        return {}

    # 3) Synthesise a multi-angle answer grounded ONLY in the findings.
    synth_prompt = (
        f"Original question: {state.get('question', '')}\n\n"
        f"Base answer: {state.get('answer', '')}\n\n"
        f"Sub-analysis findings (JSON):\n{json.dumps(findings)}\n\n"
        "Write a concise multi-angle synthesis. Reference each angle. Only use "
        "numbers present in the findings above; never invent figures."
    )
    synthesis = LLMClient().call_model(synth_prompt, system=system)

    out: dict = {"assumptions": assumptions}
    if synthesis and synthesis.strip():
        out["answer"] = synthesis.strip()
    return out
