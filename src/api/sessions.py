"""Sessions endpoints (Phase 3): create/list/open conversational sessions.

A session groups multi-turn analysis. Turns are ``messages`` (user + assistant)
each optionally linked to the ``run`` that produced them. Sessions persist
across restarts (SQLite).
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session as OrmSession

from api._common import api_error, ok
from db.models import Message, RunRow, Session as SessionRow
from db.session import get_session

router = APIRouter()


class CreateSessionRequest(BaseModel):
    title: str | None = None


def _session_dict(row: SessionRow) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "last_active_at": row.last_active_at.isoformat() if row.last_active_at else None,
    }


def _message_dict(msg: Message, run: RunRow | None) -> dict:
    result = None
    if run and run.result_json:
        try:
            result = json.loads(run.result_json)
        except (json.JSONDecodeError, TypeError):
            result = None
    return {
        "id": msg.id,
        "role": msg.role,
        "content": msg.content,
        "run_id": msg.run_id,
        "created_at": msg.created_at.isoformat() if msg.created_at else None,
        "sql": run.sql if run else None,
        "plan": run.plan if run else None,
        "status": run.status if run else None,
        "result": result,
    }


@router.post("/sessions")
def create_session(
    req: CreateSessionRequest, session: OrmSession = Depends(get_session)
) -> dict:
    row = SessionRow(title=(req.title or "New session").strip() or "New session")
    session.add(row)
    session.flush()
    return ok(_session_dict(row))


@router.get("/sessions")
def list_sessions(session: OrmSession = Depends(get_session)) -> dict:
    rows = (
        session.query(SessionRow)
        .order_by(SessionRow.last_active_at.desc(), SessionRow.created_at.desc())
        .all()
    )
    return ok([_session_dict(r) for r in rows])


@router.get("/sessions/{session_id}")
def get_session_detail(
    session_id: str, session: OrmSession = Depends(get_session)
) -> dict:
    row = session.get(SessionRow, session_id)
    if row is None:
        raise api_error("NOT_FOUND", f"Session {session_id} not found", 404)

    messages = (
        session.query(Message)
        .filter(Message.session_id == session_id)
        .order_by(Message.created_at.asc(), Message.id.asc())
        .all()
    )
    turns = []
    for msg in messages:
        run = session.get(RunRow, msg.run_id) if msg.run_id else None
        turns.append(_message_dict(msg, run))

    data = _session_dict(row)
    data["messages"] = turns
    return ok(data)
