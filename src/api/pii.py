"""PII report + mask-override endpoints (Phase 3).

``GET /datasets/{id}/pii``  — return the detection report + current overrides,
running (and persisting) detection on first access.
``PUT /datasets/{id}/pii``  — apply user overrides (mask/unmask columns) and
persist to ``datasets.pii_json``.

Envelope ``{data, error}``; 404 ``NOT_FOUND`` for an unknown dataset.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from analytics import duckdb_engine, pii
from api._common import api_error, ok
from db.models import Dataset
from db.session import get_session

router = APIRouter()


class PiiOverrideRequest(BaseModel):
    # {column_name: masked_bool} — True forces masking, False unmasks.
    overrides: dict[str, bool]


def _ensure_report(dataset: Dataset) -> dict:
    """Return the stored report, or run + persist detection if none exists yet."""
    if dataset.pii_json:
        try:
            return json.loads(dataset.pii_json)
        except (json.JSONDecodeError, TypeError):
            pass

    columns = json.loads(dataset.columns_json) if dataset.columns_json else []
    try:
        sample_rows = duckdb_engine.profile_table(dataset.table_name).get(
            "sample_rows", []
        )
    except Exception:  # noqa: BLE001 — name heuristics still run without a sample
        sample_rows = []

    report = pii.detect_pii(columns, sample_rows)
    dataset.pii_json = json.dumps(report)
    return report


@router.get("/datasets/{dataset_id}/pii")
def get_pii(dataset_id: str, session: Session = Depends(get_session)) -> dict:
    dataset = session.get(Dataset, dataset_id)
    if dataset is None:
        raise api_error("NOT_FOUND", f"Dataset {dataset_id} not found", 404)
    report = _ensure_report(dataset)
    return ok(report)


@router.put("/datasets/{dataset_id}/pii")
def put_pii(
    dataset_id: str,
    body: PiiOverrideRequest,
    session: Session = Depends(get_session),
) -> dict:
    dataset = session.get(Dataset, dataset_id)
    if dataset is None:
        raise api_error("NOT_FOUND", f"Dataset {dataset_id} not found", 404)

    report = _ensure_report(dataset)
    updated = pii.apply_overrides(report, body.overrides)
    dataset.pii_json = json.dumps(updated)
    return ok(updated)
