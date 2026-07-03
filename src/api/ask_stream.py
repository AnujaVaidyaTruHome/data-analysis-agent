"""SSE progress stream (Phase 2/3): ``GET /ask/stream``.

Emits ``text/event-stream`` events as one analysis progresses. Heuristic step
events give the UI a live progress feel; the run itself is executed by the same
session-aware ``run_agent_turn`` used by ``POST /ask`` (single source of truth).
A terminal ``{"done": true, ...}`` event carries the full result the frontend
renders — including ``session_id`` so follow-ups resolve in prior-turn context
and the thread survives a restart.

Phase 3: this handler is fully session-aware and MUST stay consistent with
``api/ask.py``. It accepts ``session_id`` / ``dataset_ids[]`` / ``deep_dive``
(exactly the params ``askStreamUrl`` sends), creates the session on the first
ask, compacts prior turns into ``history_context`` before the turn, persists the
user + assistant ``messages`` rows, bumps ``sessions.last_active_at``, and
carries ``session_id`` (+ ``assumptions`` / ``needs_clarification``) on the
terminal event.

The frontend falls back to ``POST /ask`` on stream failure, so the correctness
of the terminal payload matters most: whatever happens, we always emit exactly
one terminal ``done`` event with an honest answer.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse

from db.models import Dataset, Message, RunRow, Session as SessionRow
from db.session import create_db_session
from graph.history import build_history_context
from graph.runner import run_agent_turn
from observability.events import get_logger

router = APIRouter()
_log = get_logger("ask_stream")

_STEPS = (
    "Profiling data…",
    "Planning…",
    "Running query…",
    "Building chart…",
    "Writing answer…",
)


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


def _result_of(run: RunRow) -> dict:
    try:
        return json.loads(run.result_json) if run.result_json else {"columns": [], "rows": []}
    except (json.JSONDecodeError, TypeError):
        return {"columns": [], "rows": []}


def _chart_of(run: RunRow) -> dict | None:
    try:
        return json.loads(run.chart_spec_json) if run.chart_spec_json else None
    except (json.JSONDecodeError, TypeError):
        return None


def _assumptions_of(run: RunRow) -> list:
    try:
        return json.loads(run.assumptions_json) if run.assumptions_json else []
    except (json.JSONDecodeError, TypeError):
        return []


def _terminal_from_run(run: RunRow, session_id: str, needs_clarification) -> dict:
    return {
        "done": True,
        "run_id": run.id,
        "session_id": session_id,
        "status": run.status,
        "answer": run.answer,
        "sql": run.sql,
        "plan": run.plan,
        "result": _result_of(run),
        "chart_spec": _chart_of(run),
        "assumptions": _assumptions_of(run),
        "needs_clarification": needs_clarification,
        "tokens_in": run.tokens_in or 0,
        "tokens_out": run.tokens_out or 0,
        "cost_usd": run.cost_usd or 0.0,
        "duration_ms": run.duration_ms,
        "attempts": run.attempts,
        "error": run.error_message,
    }


def _error_terminal(session_id: str | None, answer: str, error: str) -> dict:
    return {
        "done": True,
        "run_id": None,
        "session_id": session_id,
        "status": "failed",
        "answer": answer,
        "sql": None,
        "plan": None,
        "result": {"columns": [], "rows": []},
        "chart_spec": None,
        "assumptions": [],
        "needs_clarification": None,
        "tokens_in": 0,
        "tokens_out": 0,
        "cost_usd": 0.0,
        "duration_ms": None,
        "attempts": 0,
        "error": error,
    }


def _resolve_scope(dataset_id: str, dataset_ids: list[str] | None) -> list[str]:
    """Ordered, de-duplicated dataset ids in scope (primary first)."""
    ids: list[str] = []
    for candidate in [dataset_id] + list(dataset_ids or []):
        if candidate and candidate not in ids:
            ids.append(candidate)
    return ids


def _prepare_turn(
    scope: list[str], question: str, session_id: str | None
) -> tuple[str | None, str, str | None]:
    """Validate scope, resolve/create the session, persist the user turn.

    Commits BEFORE the runner (a separate SQLite connection) writes its own run
    rows, so the write lock is released and we avoid ``database is locked``.

    Returns ``(session_id, history_context, error)`` where ``error`` is a
    human-readable string when the turn cannot start (else ``None``).
    """
    with create_db_session() as session:
        for ds_id in scope:
            if session.get(Dataset, ds_id) is None:
                return None, "", f"Dataset {ds_id} not found"

        session_row: SessionRow | None = None
        if session_id:
            session_row = session.get(SessionRow, session_id)
            if session_row is None:
                return None, "", f"Session {session_id} not found"
        else:
            title = question.strip()[:80] or "New session"
            session_row = SessionRow(title=title)
            session.add(session_row)
            session.flush()
        resolved_id = session_row.id

        history_context = build_history_context(resolved_id)

        session.add(Message(session_id=resolved_id, role="user", content=question))
        # context manager commits on exit → lock released before the runner runs.
    return resolved_id, history_context, None


def _persist_assistant(session_id: str, run_id: str, answer: str) -> None:
    """Record the assistant turn and bump the session's last_active_at."""
    with create_db_session() as session:
        session.add(
            Message(
                session_id=session_id,
                role="assistant",
                content=answer or "",
                run_id=run_id,
            )
        )
        session_row = session.get(SessionRow, session_id)
        if session_row is not None:
            session_row.last_active_at = datetime.now(timezone.utc)


async def _event_stream(
    dataset_id: str,
    question: str,
    session_id: str | None,
    dataset_ids: list[str] | None,
    deep_dive: bool,
):
    scope = _resolve_scope(dataset_id, dataset_ids)
    if not scope:
        yield _sse({"error": "No dataset_id provided"})
        yield _sse(_error_terminal(None, "No dataset was provided.", "NOT_FOUND"))
        return

    # Validate + session lifecycle + persist the user turn (off the event loop).
    try:
        resolved_session_id, history_context, prep_error = await asyncio.to_thread(
            _prepare_turn, scope, question, session_id
        )
    except Exception as exc:  # noqa: BLE001 — never hang; emit an honest terminal
        _log.error("ask_stream.prepare_failed", error=str(exc))
        yield _sse(_error_terminal(session_id, "I couldn't start the analysis.", str(exc)))
        return

    if prep_error is not None:
        yield _sse({"error": prep_error})
        yield _sse(_error_terminal(session_id, prep_error, "NOT_FOUND"))
        return

    # Emit heuristic progress steps, then run the agent, then the terminal event.
    for step in _STEPS[:2]:
        yield _sse({"step": step})
        await asyncio.sleep(0.05)

    task = asyncio.create_task(
        asyncio.to_thread(
            run_agent_turn,
            scope[0],
            question,
            session_id=resolved_session_id,
            dataset_ids=scope,
            deep_dive=deep_dive,
            history_context=history_context,
        )
    )

    # Drip the remaining steps while the run executes.
    for step in _STEPS[2:]:
        if task.done():
            break
        yield _sse({"step": step})
        await asyncio.sleep(0.05)

    try:
        run_id, final = await task
    except Exception as exc:  # noqa: BLE001 — never hang; emit an honest terminal
        _log.error("ask_stream.failed", dataset_id=scope[0], error=str(exc))
        yield _sse(
            _error_terminal(
                resolved_session_id,
                "I couldn't complete the analysis due to an internal error.",
                str(exc),
            )
        )
        return

    needs_clarification = final.get("needs_clarification")

    with create_db_session() as session:
        run = session.get(RunRow, run_id)
        terminal = (
            _terminal_from_run(run, resolved_session_id, needs_clarification)
            if run is not None
            else None
        )
        answer = run.answer if run is not None else ""

    # Persist the assistant turn + bump last_active_at (mirror POST /ask).
    try:
        _persist_assistant(resolved_session_id, run_id, answer or "")
    except Exception as exc:  # noqa: BLE001 — best-effort; the run itself is saved
        _log.error("ask_stream.persist_assistant_failed", run_id=run_id, error=str(exc))

    if terminal is None:
        terminal = _error_terminal(
            resolved_session_id,
            "The run could not be loaded after execution.",
            "run not found after execution",
        )
        terminal["run_id"] = run_id
    yield _sse(terminal)


@router.get("/ask/stream")
async def ask_stream(
    dataset_id: str,
    question: str,
    session_id: str | None = None,
    dataset_ids: list[str] | None = Query(default=None),
    deep_dive: bool = False,
) -> StreamingResponse:
    return StreamingResponse(
        _event_stream(dataset_id, question, session_id, dataset_ids, deep_dive),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
