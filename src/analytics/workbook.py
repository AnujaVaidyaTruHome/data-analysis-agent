"""Multi-sheet Excel workbook ingest (Phase 3).

A CSV or single-sheet workbook stays a single dataset (unchanged Phase-1
behaviour). A multi-sheet ``.xlsx``/``.xls`` becomes one DuckDB table + one
``datasets`` row per sheet, all grouped by a shared ``workbook_id`` so the
planner can treat the sheets as a set of joinable related tables.

This module bridges the pure :mod:`analytics.duckdb_engine` load path to the
SQLite ``datasets`` index. It writes ``Dataset`` rows via the passed-in session
(flushed, not committed — the caller owns the transaction).
"""

from __future__ import annotations

import json
import os
from uuid import uuid4

from sqlalchemy.orm import Session

from analytics import duckdb_engine
from db.models import Dataset

_EXCEL_EXTENSIONS = (".xlsx", ".xls", ".xlsm")


def sheet_names(file_path: str) -> list[str]:
    """All sheet names in an Excel workbook; ``[]`` for CSV/non-Excel files."""
    ext = os.path.splitext(file_path)[1].lower()
    if ext not in _EXCEL_EXTENSIONS:
        return []
    import pandas as pd

    return list(pd.ExcelFile(file_path).sheet_names)


def is_multi_sheet_workbook(file_path: str) -> bool:
    """True only for an Excel workbook with more than one sheet."""
    return len(sheet_names(file_path)) > 1


def ingest_workbook(
    file_path: str,
    *,
    session: Session,
    duckdb_path: str,
    name: str | None = None,
    upload_path: str | None = None,
    original_filename: str | None = None,
) -> list[tuple[Dataset, dict]]:
    """Ingest EVERY sheet of a multi-sheet workbook.

    Creates one DuckDB table + one ``datasets`` row per sheet, all sharing a
    freshly-minted ``workbook_id``. Returns a list of ``(Dataset, profile)``
    tuples in sheet order so the caller can build a response (profiles carry
    ``sample_rows``). Rows are flushed but not committed.
    """
    names = sheet_names(file_path)
    if not names:
        raise ValueError("File is not a multi-sheet Excel workbook")

    base_name = name or original_filename or os.path.basename(file_path)
    filename = original_filename or os.path.basename(file_path)
    workbook_id = str(uuid4())
    created: list[tuple[Dataset, dict]] = []

    for sheet in names:
        dataset_id = str(uuid4())
        table_name = duckdb_engine.table_name_for(dataset_id)
        profile = duckdb_engine.load_table(file_path, table_name, sheet=sheet)
        dataset = Dataset(
            id=dataset_id,
            name=f"{base_name} — {sheet}",
            original_filename=filename,
            source_type="upload",
            table_name=table_name,
            duckdb_path=duckdb_path,
            upload_path=upload_path,
            row_count=profile["row_count"],
            column_count=profile["column_count"],
            columns_json=json.dumps(profile["columns"]),
            workbook_id=workbook_id,
        )
        session.add(dataset)
        session.flush()
        created.append((dataset, profile))

    return created
