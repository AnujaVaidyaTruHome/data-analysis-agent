"""Real-Gemini integration: a completed ask captures tokens/cost and writes
the daily_cost roll-up. Uses AGENT_GEMINI_API_KEY from .env and real DuckDB.
"""

import json
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from db.models import DailyCost, Dataset, RunRow

_SALES_CSV = Path(__file__).resolve().parents[2] / "sample_data" / "sales.csv"


@pytest.fixture(autouse=True)
def _isolated_analytics(tmp_path, monkeypatch):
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
def test_ask_captures_tokens_cost_and_daily_roll_up(_isolated_db):
    import analytics.duckdb_engine as engine
    from graph.runner import run_agent

    dataset_id = _load_sales_dataset(engine, _isolated_db)

    run_id = run_agent(dataset_id, "What is the total revenue?")

    with Session(_isolated_db) as s:
        run = s.get(RunRow, run_id)
        assert run is not None
        assert run.status == "completed", f"error={run.error_message}"
        assert run.tokens_in and run.tokens_in > 0
        assert run.tokens_out and run.tokens_out > 0
        assert run.cost_usd and run.cost_usd > 0
        assert run.duration_ms is not None and run.duration_ms >= 0

        costs = s.query(DailyCost).all()
        assert len(costs) == 1
        row = costs[0]
        assert row.query_count == 1
        assert row.tokens_in == run.tokens_in
        assert row.tokens_out == run.tokens_out
        assert abs(row.cost_usd - run.cost_usd) < 1e-9

    # A second ask increments the same day's roll-up.
    run_agent(dataset_id, "What is the average revenue per row?")
    with Session(_isolated_db) as s:
        row = s.query(DailyCost).one()
        assert row.query_count == 2
