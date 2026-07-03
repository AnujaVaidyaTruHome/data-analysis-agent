"""Synchronous runner: create a run row, invoke the graph, persist the outcome."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from config.settings import get_settings
from db.models import RunRow
from db.session import create_db_session, init_db
from graph.agent import agentic_ai
from graph.state import AgentState
from observability.cost import record_daily_cost, usd_for
from observability.events import get_logger

_log = get_logger("runner")


def _append_audit(run_id: str, dataset_id: str, question: str, status: str) -> None:
    """Append one audit line; failures are non-fatal (logged, never raised)."""
    try:
        path = Path(get_settings().audit_log_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(
            {
                "ts": datetime.now(timezone.utc).isoformat(),
                "run_id": run_id,
                "dataset_id": dataset_id,
                "question": question,
                "status": status,
            }
        )
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception as exc:  # noqa: BLE001 — audit is best-effort
        _log.warning("audit.write_failed", run_id=run_id, error=str(exc))


def run_agent_turn(
    dataset_id: str,
    question: str,
    *,
    session_id: str | None = None,
    dataset_ids: list[str] | None = None,
    deep_dive: bool = False,
    history_context: str | None = None,
    skip_clarify: bool = False,
) -> tuple[str, dict]:
    """Run one analysis turn; return ``(run_id, final_state)``.

    Phase 3: threads ``session_id`` / ``dataset_ids`` (multi-file JOIN) /
    ``deep_dive`` / ``history_context`` into the graph and persists the P3 run
    fields (session_id, assumptions). A paused clarification run is persisted
    with ``status="paused"`` and its ``needs_clarification`` payload.
    """
    init_db()

    with create_db_session() as session:
        run = RunRow(
            status="pending",
            dataset_id=dataset_id,
            session_id=session_id,
            question=question,
            attempts=0,
        )
        session.add(run)
        session.flush()
        run_id = run.id

    _log.info("run.start", run_id=run_id, dataset_id=dataset_id, question=question)
    start = time.perf_counter()

    initial: AgentState = {
        "run_id": run_id,
        "dataset_id": dataset_id,
        "dataset_ids": list(dataset_ids) if dataset_ids else [],
        "session_id": session_id,
        "question": question,
        "deep_dive": bool(deep_dive),
        "history_context": history_context or "",
        "skip_clarify": bool(skip_clarify),
        "attempts": 0,
        "error": None,
    }
    config = {"configurable": {"thread_id": run_id}}
    final = agentic_ai.invoke(initial, config=config)

    if final.get("needs_clarification"):
        status = "paused"
    else:
        status = final.get("status") or ("failed" if final.get("error") else "completed")
    result_json = json.dumps(
        {
            "columns": final.get("result_columns") or [],
            "rows": final.get("result_rows") or [],
        }
    )
    duration_ms = round((time.perf_counter() - start) * 1000)

    tokens_in = int(final.get("tokens_in", 0) or 0)
    tokens_out = int(final.get("tokens_out", 0) or 0)
    cost_usd = usd_for(tokens_in, tokens_out, get_settings().llm_model)
    chart_spec = final.get("chart_spec")
    chart_spec_json = json.dumps(chart_spec) if chart_spec else None
    assumptions = final.get("assumptions") or []
    assumptions_json = json.dumps(assumptions) if assumptions else None
    needs_clarification = final.get("needs_clarification")

    with create_db_session() as session:
        run = session.get(RunRow, run_id)
        run.plan = final.get("plan")
        run.sql = final.get("sql")
        run.answer = final.get("answer") or (
            needs_clarification.get("question") if needs_clarification else None
        )
        run.result_json = result_json
        run.attempts = final.get("attempts", 0)
        run.status = status
        run.error_message = final.get("error")
        run.chart_spec_json = chart_spec_json
        run.assumptions_json = assumptions_json
        run.tokens_in = tokens_in
        run.tokens_out = tokens_out
        run.cost_usd = cost_usd
        run.duration_ms = duration_ms
        record_daily_cost(
            session,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=cost_usd,
        )

    _append_audit(run_id, dataset_id, question, status)
    _log.info(
        "run.end",
        run_id=run_id,
        status=status,
        attempts=final.get("attempts", 0),
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        cost_usd=cost_usd,
        latency_ms=duration_ms,
    )
    return run_id, final


def run_agent(
    dataset_id: str,
    question: str,
    *,
    session_id: str | None = None,
    dataset_ids: list[str] | None = None,
    deep_dive: bool = False,
    history_context: str | None = None,
    skip_clarify: bool = False,
) -> str:
    """Back-compat wrapper: run one turn and return only the persisted run_id."""
    run_id, _ = run_agent_turn(
        dataset_id,
        question,
        session_id=session_id,
        dataset_ids=dataset_ids,
        deep_dive=deep_dive,
        history_context=history_context,
        skip_clarify=skip_clarify,
    )
    return run_id
