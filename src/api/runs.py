"""Run detail endpoint (Phase 1): recorded analysis code + answer."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from api._common import api_error, ok
from db.models import RunRow
from db.session import get_session

router = APIRouter()


def _result(run: RunRow) -> dict:
    try:
        return json.loads(run.result_json) if run.result_json else {"columns": [], "rows": []}
    except (json.JSONDecodeError, TypeError):
        return {"columns": [], "rows": []}


@router.get("/runs/{run_id}")
def get_run(run_id: str, session: Session = Depends(get_session)) -> dict:
    run = session.get(RunRow, run_id)
    if run is None:
        raise api_error("NOT_FOUND", f"Run {run_id} not found", 404)
    return ok(
        {
            "run_id": run.id,
            "status": run.status,
            "question": run.question,
            "plan": run.plan,
            "sql": run.sql,
            "answer": run.answer,
            "result": _result(run),
            "attempts": run.attempts,
            "created_at": run.created_at.isoformat() if run.created_at else None,
            "error": run.error_message,
        }
    )
