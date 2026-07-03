"""End-to-end analysis-pipeline tests — real Gemini via AGENT_GEMINI_API_KEY.

Uses the conftest ``_isolated_db`` (isolated SQLite metadata) plus a per-test
isolated DuckDB / uploads / audit path so nothing under ``data/`` is touched.
"""

import json
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from db.models import Dataset, RunRow

_SALES_CSV = Path(__file__).resolve().parents[2] / "sample_data" / "sales.csv"
_TRUE_TOTAL = 8000.0


@pytest.fixture(autouse=True)
def _isolated_analytics(tmp_path, monkeypatch):
    """Point DuckDB / uploads / audit at a tmp dir; reset settings + connections."""
    import config.settings as cfg
    import analytics.duckdb_engine as engine

    monkeypatch.setenv("AGENT_DUCKDB_PATH", str(tmp_path / "analytics.duckdb"))
    monkeypatch.setenv("AGENT_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("AGENT_AUDIT_LOG_PATH", str(tmp_path / "audit" / "audit.log"))
    cfg._settings = None
    engine._connections.clear()
    yield
    for conn in engine._connections.values():
        try:
            conn.close()
        except Exception:
            pass
    engine._connections.clear()
    cfg._settings = None


def _load_sales_dataset(engine, db_engine) -> str:
    """Load sales.csv into DuckDB and insert a matching Dataset row; return id."""
    dataset_id = str(uuid4())
    table_name = engine.table_name_for(dataset_id)
    profile = engine.load_table(str(_SALES_CSV), table_name)
    with Session(db_engine) as s:
        s.add(
            Dataset(
                id=dataset_id,
                name="sales",
                original_filename="sales.csv",
                source_type="upload",
                table_name=table_name,
                duckdb_path="unused-in-test",
                upload_path=str(_SALES_CSV),
                row_count=profile["row_count"],
                column_count=profile["column_count"],
                columns_json=json.dumps(profile["columns"]),
            )
        )
        s.commit()
    return dataset_id


@pytest.mark.usefixtures("_require_llm_key")
def test_total_revenue_end_to_end(_isolated_db):
    import analytics.duckdb_engine as engine
    from graph.runner import run_agent

    dataset_id = _load_sales_dataset(engine, _isolated_db)

    run_id = run_agent(dataset_id, "What is the total revenue?")

    with Session(_isolated_db) as s:
        run = s.get(RunRow, run_id)

    assert run is not None
    assert run.status == "completed", f"error={run.error_message}"
    assert run.sql and "select" in run.sql.lower()
    assert run.answer and "8000" in run.answer.replace(",", "").replace(" ", "")

    # The recorded SQL, re-executed, reproduces the true total.
    result = engine.execute_read_only(run.sql)
    numeric = []
    for row in result["rows"]:
        for cell in row:
            try:
                numeric.append(float(str(cell).replace(",", "")))
            except (TypeError, ValueError):
                continue
    assert any(abs(v - _TRUE_TOTAL) < 0.5 for v in numeric), (
        f"recorded SQL did not reproduce {_TRUE_TOTAL}: {result}"
    )


@pytest.mark.usefixtures("_require_llm_key")
def test_unanswerable_question_never_crashes(_isolated_db):
    """A garbage question ends completed/failed with an honest answer, no crash."""
    import analytics.duckdb_engine as engine
    from graph.runner import run_agent

    dataset_id = _load_sales_dataset(engine, _isolated_db)

    run_id = run_agent(
        dataset_id, "What is the airspeed velocity of an unladen swallow?"
    )

    with Session(_isolated_db) as s:
        run = s.get(RunRow, run_id)

    assert run is not None
    assert run.status in ("completed", "failed")
    assert run.answer and run.answer.strip()
