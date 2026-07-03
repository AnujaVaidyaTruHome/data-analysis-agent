"""Data-quality report endpoint (P2)."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from analytics.quality import analyze_quality
from api._common import api_error, ok
from db.models import Dataset
from db.session import get_session

router = APIRouter()


@router.get("/datasets/{dataset_id}/quality")
def get_quality(dataset_id: str, session: Session = Depends(get_session)) -> dict:
    dataset = session.get(Dataset, dataset_id)
    if dataset is None:
        raise api_error("NOT_FOUND", f"Dataset {dataset_id} not found", 404)

    report = analyze_quality(dataset.table_name)
    # Cache the computed report on the dataset row.
    dataset.quality_json = json.dumps(report)
    session.flush()

    return ok(report)
