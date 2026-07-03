"""Analysis endpoint (Phase 1): POST /ask runs the LangGraph agent synchronously."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from api._common import api_error, ok
from db.models import Dataset, RunRow
from db.session import get_session
from graph.runner import run_agent

router = APIRouter()


class AskRequest(BaseModel):
    dataset_id: str
    question: str
    session_id: str | None = None  # accepted, ignored until Phase 3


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


@router.post("/ask")
def ask(req: AskRequest, session: Session = Depends(get_session)) -> dict:
    dataset = session.get(Dataset, req.dataset_id)
    if dataset is None:
        raise api_error("NOT_FOUND", f"Dataset {req.dataset_id} not found", 404)

    run_id = run_agent(req.dataset_id, req.question)
    run = session.get(RunRow, run_id)
    if run is None:
        raise api_error("INTERNAL", "Run not found after creation", 500)

    return ok(
        {
            "run_id": run.id,
            "status": run.status,
            "answer": run.answer,
            "sql": run.sql,
            "plan": run.plan,
            "result": _result(run),
            "chart_spec": _chart_spec(run),
            "tokens_in": run.tokens_in or 0,
            "tokens_out": run.tokens_out or 0,
            "cost_usd": run.cost_usd or 0.0,
            "duration_ms": run.duration_ms,
            "attempts": run.attempts,
            "error": run.error_message,
        }
    )
