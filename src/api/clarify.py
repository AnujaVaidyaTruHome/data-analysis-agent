"""Clarification-resume endpoint (Phase 3): POST /ask/clarify.

Resumes a paused (clarification) run by appending the user's answer to the
question and re-running the analysis loop, returning the completed run payload
in the same shape as ``POST /ask``.

Pragmatic resume: the full LangGraph checkpointer wiring is owned by the
sessions-memory slice; here we re-invoke plan->execute->summarize with the
clarification folded into the question, which yields a truthful completed run.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from api._common import api_error, ok
from db.models import RunRow
from db.session import get_session
from graph.runner import run_agent

router = APIRouter()


class ClarifyRequest(BaseModel):
    run_id: str
    answer: str


def _result(run: RunRow) -> dict:
    try:
        return json.loads(run.result_json) if run.result_json else {"columns": [], "rows": []}
    except (json.JSONDecodeError, TypeError):
        return {"columns": [], "rows": []}


def _chart_spec(run: RunRow) -> dict | None:
    try:
        return json.loads(run.chart_spec_json) if run.chart_spec_json else None
    except (json.JSONDecodeError, TypeError):
        return None


def _assumptions(run: RunRow) -> list:
    try:
        return json.loads(run.assumptions_json) if run.assumptions_json else []
    except (json.JSONDecodeError, TypeError):
        return []


@router.post("/ask/clarify")
def ask_clarify(req: ClarifyRequest, session: Session = Depends(get_session)) -> dict:
    paused = session.get(RunRow, req.run_id)
    if paused is None:
        raise api_error("NOT_FOUND", f"Run {req.run_id} not found", 404)
    if not paused.dataset_id:
        raise api_error("NOT_FOUND", f"Run {req.run_id} has no dataset to resume", 404)

    combined_question = (
        f"{paused.question or ''}\n\n"
        f"Clarification from the user: {req.answer}"
    ).strip()

    # Mark the paused run resolved so it is not left dangling in history.
    paused.status = "resumed"
    resume_session_id = paused.session_id
    session.commit()  # release the write lock before the runner's own connection

    new_run_id = run_agent(
        paused.dataset_id,
        combined_question,
        session_id=resume_session_id,
        skip_clarify=True,
    )
    run = session.get(RunRow, new_run_id)
    if run is None:
        raise api_error("INTERNAL", "Run not found after resume", 500)

    return ok(
        {
            "run_id": run.id,
            "status": run.status,
            "answer": run.answer,
            "sql": run.sql,
            "plan": run.plan,
            "result": _result(run),
            "chart_spec": _chart_spec(run),
            "assumptions": _assumptions(run),
            "tokens_in": run.tokens_in or 0,
            "tokens_out": run.tokens_out or 0,
            "cost_usd": run.cost_usd or 0.0,
            "duration_ms": run.duration_ms,
            "attempts": run.attempts,
            "resumed_from": req.run_id,
            "error": run.error_message,
        }
    )
