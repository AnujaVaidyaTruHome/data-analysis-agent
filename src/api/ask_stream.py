"""SSE progress stream (Phase 2): ``GET /ask/stream``.

Emits ``text/event-stream`` events as one analysis progresses. Heuristic step
events give the UI a live progress feel; the run itself is executed by the same
synchronous ``run_agent`` used by ``POST /ask`` (single source of truth — it
persists the run and writes the ``daily_cost`` roll-up). A terminal
``{"done": true, ...}`` event carries the full result the frontend renders.

The frontend falls back to ``POST /ask`` on stream failure, so the correctness
of the terminal payload matters most: whatever happens, we always emit exactly
one terminal ``done`` event with an honest answer.
"""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from db.models import Dataset, RunRow
from db.session import create_db_session
from graph.runner import run_agent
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


def _terminal_from_run(run: RunRow) -> dict:
    return {
        "done": True,
        "run_id": run.id,
        "status": run.status,
        "answer": run.answer,
        "sql": run.sql,
        "plan": run.plan,
        "result": _result_of(run),
        "chart_spec": _chart_of(run),
        "tokens_in": run.tokens_in or 0,
        "tokens_out": run.tokens_out or 0,
        "cost_usd": run.cost_usd or 0.0,
        "duration_ms": run.duration_ms,
        "attempts": run.attempts,
        "error": run.error_message,
    }


async def _event_stream(dataset_id: str, question: str):
    # Validate the dataset exists up front.
    with create_db_session() as session:
        dataset = session.get(Dataset, dataset_id)
        exists = dataset is not None

    if not exists:
        yield _sse({"error": f"Dataset {dataset_id} not found"})
        yield _sse(
            {
                "done": True,
                "run_id": None,
                "status": "failed",
                "answer": f"Dataset {dataset_id} was not found.",
                "sql": None,
                "plan": None,
                "result": {"columns": [], "rows": []},
                "chart_spec": None,
                "tokens_in": 0,
                "tokens_out": 0,
                "cost_usd": 0.0,
                "duration_ms": None,
                "attempts": 0,
                "error": "NOT_FOUND",
            }
        )
        return

    # Emit heuristic progress steps, then run the agent, then the terminal event.
    for step in _STEPS[:2]:
        yield _sse({"step": step})
        await asyncio.sleep(0.05)

    task = asyncio.create_task(asyncio.to_thread(run_agent, dataset_id, question))

    # Drip the remaining steps while the run executes.
    for step in _STEPS[2:]:
        if task.done():
            break
        yield _sse({"step": step})
        await asyncio.sleep(0.05)

    try:
        run_id = await task
    except Exception as exc:  # noqa: BLE001 — never hang; emit an honest terminal
        _log.error("ask_stream.failed", dataset_id=dataset_id, error=str(exc))
        yield _sse(
            {
                "done": True,
                "run_id": None,
                "status": "failed",
                "answer": "I couldn't complete the analysis due to an internal error.",
                "sql": None,
                "plan": None,
                "result": {"columns": [], "rows": []},
                "chart_spec": None,
                "tokens_in": 0,
                "tokens_out": 0,
                "cost_usd": 0.0,
                "duration_ms": None,
                "attempts": 0,
                "error": str(exc),
            }
        )
        return

    with create_db_session() as session:
        run = session.get(RunRow, run_id)
        terminal = _terminal_from_run(run) if run is not None else None

    if terminal is None:
        terminal = {
            "done": True,
            "run_id": run_id,
            "status": "failed",
            "answer": "The run could not be loaded after execution.",
            "sql": None,
            "plan": None,
            "result": {"columns": [], "rows": []},
            "chart_spec": None,
            "tokens_in": 0,
            "tokens_out": 0,
            "cost_usd": 0.0,
            "duration_ms": None,
            "attempts": 0,
            "error": "run not found after execution",
        }
    yield _sse(terminal)


@router.get("/ask/stream")
async def ask_stream(dataset_id: str, question: str) -> StreamingResponse:
    return StreamingResponse(
        _event_stream(dataset_id, question),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
