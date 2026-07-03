"""Run endpoints: detail (P1), history list + full-result CSV export (P2)."""

from __future__ import annotations

import csv
import io
import json

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from analytics import duckdb_engine
from api._common import api_error, ok
from db.models import Dataset, RunRow
from db.session import get_session
from observability.events import get_logger

router = APIRouter()

_log = get_logger("runs_api")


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


@router.get("/runs")
def list_runs(
    limit: int = Query(default=50, ge=1, le=500),
    session: Session = Depends(get_session),
) -> dict:
    """Run-history list, newest first."""
    rows = session.execute(
        select(RunRow).order_by(RunRow.created_at.desc()).limit(limit)
    ).scalars().all()
    summaries = [
        {
            "run_id": run.id,
            "question": run.question,
            "status": run.status,
            "created_at": run.created_at.isoformat() if run.created_at else None,
            "answer": run.answer,
            "attempts": run.attempts,
        }
        for run in rows
    ]
    return ok(summaries)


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
            # Phase 2 additive fields
            "chart_spec": _chart_spec(run),
            "tokens_in": run.tokens_in,
            "tokens_out": run.tokens_out,
            "cost_usd": run.cost_usd,
            "duration_ms": run.duration_ms,
        }
    )


def _preview_csv_stream(result: dict):
    """Fallback: stream the stored (capped) preview result as CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(result.get("columns", []))
    yield buf.getvalue()
    buf.seek(0)
    buf.truncate(0)
    for row in result.get("rows", []):
        writer.writerow(row)
        yield buf.getvalue()
        buf.seek(0)
        buf.truncate(0)


def _full_csv_stream(columns: list, rows) -> "object":
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(columns)
    yield buf.getvalue()
    buf.seek(0)
    buf.truncate(0)
    for row in rows:
        writer.writerow(row)
        yield buf.getvalue()
        buf.seek(0)
        buf.truncate(0)


@router.get("/runs/{run_id}/export.csv")
def export_run_csv(run_id: str, session: Session = Depends(get_session)):
    """Stream the run's FULL result as CSV.

    The stored ``result_json`` is only a capped preview, so re-run the recorded
    (read-only, validated) SQL against DuckDB and stream the ENTIRE result set.
    Falls back to the stored preview if the re-run is not possible.
    """
    run = session.get(RunRow, run_id)
    if run is None:
        raise api_error("NOT_FOUND", f"Run {run_id} not found", 404)

    filename = f"run_{run_id[:8]}.csv"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}

    stream = None
    if run.sql and duckdb_engine.is_read_only_select(run.sql):
        try:
            columns, rows = duckdb_engine.open_read_only(run.sql)
            stream = _full_csv_stream(columns, rows)
        except Exception as exc:  # noqa: BLE001 — fall back to stored preview
            _log.warning("export.rerun_failed", run_id=run_id, error=str(exc))
            stream = None

    if stream is None:
        stream = _preview_csv_stream(_result(run))

    return StreamingResponse(stream, media_type="text/csv", headers=headers)
