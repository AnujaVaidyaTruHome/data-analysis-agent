"""Dataset library endpoints (Phase 3).

Browse the full library of datasets (uploads + derived), open one dataset's
profile, attach a dataset to a session, and delete a dataset (dropping its
DuckDB table + upload files while retaining referencing runs — history is
immutable).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from analytics import duckdb_engine
from api._common import api_error, ok
from db.models import Dataset, Session as SessionRow
from db.session import get_session

router = APIRouter()


class AttachRequest(BaseModel):
    session_id: str


def _library_item(dataset: Dataset) -> dict:
    return {
        "dataset_id": dataset.id,
        "name": dataset.name,
        "source_type": dataset.source_type,
        "row_count": dataset.row_count,
        "column_count": dataset.column_count,
        "workbook_id": dataset.workbook_id,
        "parent_dataset_id": dataset.parent_dataset_id,
        "session_id": dataset.session_id,
        "created_at": dataset.created_at.isoformat() if dataset.created_at else None,
    }


@router.get("/library")
def list_library(session: Session = Depends(get_session)) -> dict:
    rows = session.execute(
        select(Dataset).order_by(Dataset.created_at.desc())
    ).scalars().all()
    return ok([_library_item(ds) for ds in rows])


@router.get("/library/{dataset_id}")
def get_library_item(
    dataset_id: str, session: Session = Depends(get_session)
) -> dict:
    dataset = session.get(Dataset, dataset_id)
    if dataset is None:
        raise api_error("NOT_FOUND", f"Dataset {dataset_id} not found", 404)

    sample_rows: list = []
    try:
        sample_rows = duckdb_engine.profile_table(dataset.table_name).get(
            "sample_rows", []
        )
    except Exception:  # noqa: BLE001 — sample is best-effort; stored profile stands
        sample_rows = []

    payload = _library_item(dataset)
    payload["columns"] = json.loads(dataset.columns_json)
    payload["sample_rows"] = sample_rows
    return ok(payload)


@router.post("/library/{dataset_id}/attach")
def attach_to_session(
    dataset_id: str,
    req: AttachRequest,
    session: Session = Depends(get_session),
) -> dict:
    dataset = session.get(Dataset, dataset_id)
    if dataset is None:
        raise api_error("NOT_FOUND", f"Dataset {dataset_id} not found", 404)
    if session.get(SessionRow, req.session_id) is None:
        raise api_error("NOT_FOUND", f"Session {req.session_id} not found", 404)

    dataset.session_id = req.session_id
    session.flush()
    return ok(
        {"dataset_id": dataset.id, "session_id": dataset.session_id, "attached": True}
    )


@router.delete("/datasets/{dataset_id}")
def delete_dataset(
    dataset_id: str, session: Session = Depends(get_session)
) -> dict:
    dataset = session.get(Dataset, dataset_id)
    if dataset is None:
        raise api_error("NOT_FOUND", f"Dataset {dataset_id} not found", 404)

    # Drop the DuckDB table (best-effort; never blocks metadata deletion).
    try:
        duckdb_engine.drop_table(dataset.table_name)
    except Exception:  # noqa: BLE001 — log-and-continue; row still removed
        pass

    # Remove stored upload files (the {dataset_id}/ upload directory).
    if dataset.upload_path:
        upload_dir = Path(dataset.upload_path).parent
        try:
            if upload_dir.exists():
                shutil.rmtree(upload_dir, ignore_errors=True)
        except Exception:  # noqa: BLE001
            pass

    # Referencing runs are retained (history is immutable); only the index row
    # and its compute/table/files are removed here.
    session.delete(dataset)
    session.flush()
    return ok({"dataset_id": dataset_id, "deleted": True})
