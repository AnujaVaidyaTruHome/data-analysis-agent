"""Derive-to-dataset endpoint (P2): save a query result as a derived dataset."""

from __future__ import annotations

import json
from uuid import uuid4

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from analytics import duckdb_engine
from api._common import api_error, ok
from config.settings import get_settings
from db.models import Dataset, RunRow
from db.session import get_session

router = APIRouter()


class DeriveRequest(BaseModel):
    run_id: str | None = None
    sql: str | None = None
    name: str | None = None


@router.post("/datasets/{dataset_id}/derive")
def derive_dataset(
    dataset_id: str,
    req: DeriveRequest,
    session: Session = Depends(get_session),
) -> dict:
    parent = session.get(Dataset, dataset_id)
    if parent is None:
        raise api_error("NOT_FOUND", f"Dataset {dataset_id} not found", 404)

    # Resolve the SELECT to materialise: either a recorded run's SQL or raw SQL.
    sql: str | None = None
    default_name: str | None = None
    if req.run_id:
        run = session.get(RunRow, req.run_id)
        if run is None:
            raise api_error("NOT_FOUND", f"Run {req.run_id} not found", 404)
        sql = run.sql
        default_name = (run.question or "Derived dataset")[:80]
    elif req.sql:
        sql = req.sql
        default_name = req.name or "Derived dataset"

    if not sql:
        raise api_error("BAD_REQUEST", "Provide either run_id or sql", 400)
    if not duckdb_engine.is_read_only_select(sql):
        raise api_error("BAD_REQUEST", "SQL must be a single read-only SELECT", 400)

    settings = get_settings()
    new_id = str(uuid4())
    table_name = duckdb_engine.table_name_for(new_id)

    try:
        profile = duckdb_engine.create_table_as(table_name, sql)
    except ValueError as exc:
        raise api_error("UNPARSEABLE", str(exc), 422)

    name = req.name or default_name or "Derived dataset"
    dataset = Dataset(
        id=new_id,
        name=name,
        original_filename=name,
        source_type="derived",
        table_name=table_name,
        duckdb_path=settings.duckdb_path,
        upload_path=None,
        parent_dataset_id=dataset_id,
        row_count=profile["row_count"],
        column_count=profile["column_count"],
        columns_json=json.dumps(profile["columns"]),
    )
    session.add(dataset)
    session.flush()

    return ok(
        {
            "dataset_id": dataset.id,
            "name": dataset.name,
            "source_type": dataset.source_type,
            "parent_dataset_id": dataset_id,
            "row_count": dataset.row_count,
            "column_count": dataset.column_count,
            "columns": profile["columns"],
            "sample_rows": profile.get("sample_rows", []),
            "extra_sheets_present": False,
        }
    )
