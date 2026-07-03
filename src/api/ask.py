"""Analysis endpoint: POST /ask runs the LangGraph agent synchronously.

Phase 3 extends the body with ``session_id`` (multi-turn context; a session is
created on the first ask when absent), ``dataset_ids[]`` (multi-file JOIN,
backward-compatible with the single ``dataset_id``), and ``deep_dive``. Each
turn compacts prior turns into ``history_context``, invokes the graph, persists
the run + the user/assistant ``messages``, and bumps ``sessions.last_active_at``.
A paused clarification run returns ``status="paused"`` + ``needs_clarification``.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from api._common import api_error, ok
from db.models import Dataset, Message, RunRow, Session as SessionRow
from db.session import get_session
from graph.history import build_history_context
from graph.runner import run_agent_turn

router = APIRouter()


class AskRequest(BaseModel):
    dataset_id: str | None = None
    dataset_ids: list[str] | None = None  # P3: multi-file scope (JOINs)
    question: str
    session_id: str | None = None  # P3: multi-turn; created on first ask if absent
    deep_dive: bool = False  # P3: multi-angle mode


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


def _resolve_scope(req: AskRequest) -> list[str]:
    """Ordered, de-duplicated dataset ids in scope (primary first)."""
    ids: list[str] = []
    for candidate in [req.dataset_id] + list(req.dataset_ids or []):
        if candidate and candidate not in ids:
            ids.append(candidate)
    return ids


@router.post("/ask")
def ask(req: AskRequest, session: Session = Depends(get_session)) -> dict:
    scope = _resolve_scope(req)
    if not scope:
        raise api_error("NOT_FOUND", "No dataset_id provided", 404)
    for ds_id in scope:
        if session.get(Dataset, ds_id) is None:
            raise api_error("NOT_FOUND", f"Dataset {ds_id} not found", 404)

    # Session lifecycle: reuse the given session, else create one on first ask.
    session_row: SessionRow | None = None
    if req.session_id:
        session_row = session.get(SessionRow, req.session_id)
        if session_row is None:
            raise api_error("NOT_FOUND", f"Session {req.session_id} not found", 404)
    else:
        title = req.question.strip()[:80] or "New session"
        session_row = SessionRow(title=title)
        session.add(session_row)
        session.flush()
    session_id = session_row.id

    # Compact prior turns BEFORE this turn is persisted so the graph sees history.
    history_context = build_history_context(session_id)

    # Record the user turn and COMMIT so the write lock is released before the
    # runner (a separate SQLite connection) writes its own run rows.
    session.add(Message(session_id=session_id, role="user", content=req.question))
    session.commit()

    primary = scope[0]
    run_id, final = run_agent_turn(
        primary,
        req.question,
        session_id=session_id,
        dataset_ids=scope,
        deep_dive=req.deep_dive,
        history_context=history_context,
    )
    run = session.get(RunRow, run_id)
    if run is None:
        raise api_error("INTERNAL", "Run not found after creation", 500)

    needs_clarification = final.get("needs_clarification")

    # Record the assistant turn (question when paused, else the answer).
    assistant_content = run.answer or ""
    session.add(
        Message(
            session_id=session_id,
            role="assistant",
            content=assistant_content,
            run_id=run_id,
        )
    )
    session_row.last_active_at = datetime.now(timezone.utc)
    session.commit()

    return ok(
        {
            "run_id": run.id,
            "session_id": session_id,
            "status": run.status,
            "answer": run.answer,
            "sql": run.sql,
            "plan": run.plan,
            "result": _result(run),
            "chart_spec": _chart_spec(run),
            "assumptions": _assumptions(run),
            "needs_clarification": needs_clarification,
            "tokens_in": run.tokens_in or 0,
            "tokens_out": run.tokens_out or 0,
            "cost_usd": run.cost_usd or 0.0,
            "duration_ms": run.duration_ms,
            "attempts": run.attempts,
            "error": run.error_message,
        }
    )
