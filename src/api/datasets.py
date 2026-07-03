"""Dataset ingest + profile endpoints (Phase 1)."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from analytics import duckdb_engine, workbook
from api._common import api_error, ok
from config.settings import get_settings
from db.models import Dataset
from db.session import get_session

router = APIRouter()


def _profile_payload(dataset: Dataset, sample_rows: list, extra_sheets: bool) -> dict:
    return {
        "dataset_id": dataset.id,
        "name": dataset.name,
        "row_count": dataset.row_count,
        "column_count": dataset.column_count,
        "columns": json.loads(dataset.columns_json),
        "sample_rows": sample_rows,
        "extra_sheets_present": extra_sheets,
    }


@router.post("/datasets")
async def create_dataset(
    file: UploadFile | None = File(default=None),
    name: str | None = Form(default=None),
    session: Session = Depends(get_session),
) -> dict:
    if file is None or not file.filename:
        raise api_error("BAD_UPLOAD", "No file provided", 400)

    content = await file.read()
    if not content:
        raise api_error("BAD_UPLOAD", "Uploaded file is empty", 400)

    settings = get_settings()
    dataset_id = str(uuid4())
    dest_dir = Path(settings.upload_dir) / dataset_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / file.filename
    dest.write_bytes(content)

    # Multi-sheet Excel workbook → one dataset per sheet, grouped by workbook_id.
    try:
        multi_sheet = workbook.is_multi_sheet_workbook(str(dest))
    except Exception:  # noqa: BLE001 — unreadable workbook falls to single path
        multi_sheet = False

    if multi_sheet:
        try:
            created = workbook.ingest_workbook(
                str(dest),
                session=session,
                duckdb_path=settings.duckdb_path,
                name=name,
                upload_path=str(dest),
                original_filename=file.filename,
            )
        except ValueError as exc:
            raise api_error("UNPARSEABLE", str(exc), 422)

        primary, primary_profile = created[0]
        payload = _profile_payload(
            primary, primary_profile.get("sample_rows", []), True
        )
        payload["workbook_id"] = primary.workbook_id
        payload["datasets"] = [
            {
                "dataset_id": ds.id,
                "name": ds.name,
                "row_count": ds.row_count,
                "column_count": ds.column_count,
                "workbook_id": ds.workbook_id,
            }
            for ds, _ in created
        ]
        return ok(payload)

    table_name = duckdb_engine.table_name_for(dataset_id)
    try:
        profile = duckdb_engine.load_table(str(dest), table_name)
    except ValueError as exc:
        # load_table drops any partial table; leave no orphan DB row.
        raise api_error("UNPARSEABLE", str(exc), 422)

    dataset = Dataset(
        id=dataset_id,
        name=name or file.filename,
        original_filename=file.filename,
        source_type="upload",
        table_name=table_name,
        duckdb_path=settings.duckdb_path,
        upload_path=str(dest),
        row_count=profile["row_count"],
        column_count=profile["column_count"],
        columns_json=json.dumps(profile["columns"]),
    )
    session.add(dataset)
    session.flush()

    return ok(
        _profile_payload(
            dataset,
            profile.get("sample_rows", []),
            profile.get("extra_sheets_present", False),
        )
    )


@router.get("/datasets/{dataset_id}")
def get_dataset(dataset_id: str, session: Session = Depends(get_session)) -> dict:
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

    return ok(_profile_payload(dataset, sample_rows, False))
