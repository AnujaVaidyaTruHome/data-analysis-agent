"""HTTP-level tests for the P2 history / quality / export / cost / derive API.

Pure data endpoints — no Gemini required. Uses the conftest ``api_client`` +
isolated SQLite, plus a per-test isolated DuckDB / uploads path.
"""

import csv
import io
import json
from pathlib import Path

import pytest

from analytics.duckdb_engine import table_name_for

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


def _upload_sales(api_client):
    with _SALES_CSV.open("rb") as fh:
        return api_client.post(
            "/datasets",
            files={"file": ("sales.csv", fh.read(), "text/csv")},
        )


def _make_run(dataset_id: str, sql: str, preview_rows: int) -> str:
    from db.models import RunRow
    from db.session import create_db_session

    result = {
        "columns": ["x"],
        "rows": [[i] for i in range(preview_rows)],
    }
    with create_db_session() as s:
        run = RunRow(
            status="completed",
            dataset_id=dataset_id,
            question="history question",
            plan="p",
            sql=sql,
            answer="an answer",
            result_json=json.dumps(result),
            attempts=1,
        )
        s.add(run)
        s.flush()
        return run.id


def test_list_runs_returns_created_run_newest_first(api_client):
    ds = _upload_sales(api_client).json()["data"]["dataset_id"]
    run_id = _make_run(ds, f"SELECT order_id AS x FROM {table_name_for(ds)}", 5)

    r = api_client.get("/runs")
    assert r.status_code == 200, r.text
    runs = r.json()["data"]
    assert isinstance(runs, list)
    ids = [row["run_id"] for row in runs]
    assert run_id in ids
    first = next(row for row in runs if row["run_id"] == run_id)
    assert first["question"] == "history question"
    assert first["status"] == "completed"
    assert first["answer"] == "an answer"
    assert first["attempts"] == 1
    assert first["created_at"]


def test_export_csv_streams_full_result_beyond_preview_cap(api_client):
    """The recorded SQL returns 225 rows (15x15 self-join); the stored preview is
    capped at 50, but export must stream ALL 225 by re-running the SQL."""
    ds = _upload_sales(api_client).json()["data"]["dataset_id"]
    table = table_name_for(ds)
    sql = f"SELECT a.order_id AS x FROM {table} a, {table} b"
    run_id = _make_run(ds, sql, preview_rows=50)

    r = api_client.get(f"/runs/{run_id}/export.csv")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/csv")
    assert f'run_{run_id[:8]}.csv' in r.headers["content-disposition"]

    reader = list(csv.reader(io.StringIO(r.text)))
    header, data_rows = reader[0], reader[1:]
    assert header == ["x"]
    assert len(data_rows) == 225  # full result, not the 50-row preview cap


def test_export_csv_unknown_run_404(api_client):
    r = api_client.get("/runs/nope/export.csv")
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "NOT_FOUND"


def test_daily_cost_zero_shape_when_no_cost(api_client):
    from datetime import date

    r = api_client.get("/cost/daily")
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data == {
        "date": date.today().isoformat(),
        "query_count": 0,
        "tokens_in": 0,
        "tokens_out": 0,
        "cost_usd": 0.0,
    }


def test_quality_report_flags_and_caches(api_client, tmp_path):
    # Upload a CSV with a null and a fully-duplicate row.
    bad = tmp_path / "bad.csv"
    bad.write_text("id,val\n1,10\n2,\n1,10\n")
    with bad.open("rb") as fh:
        up = api_client.post(
            "/datasets", files={"file": ("bad.csv", fh.read(), "text/csv")}
        )
    ds = up.json()["data"]["dataset_id"]

    r = api_client.get(f"/datasets/{ds}/quality")
    assert r.status_code == 200, r.text
    report = r.json()["data"]
    assert report["row_count"] == 3
    issues = {(f["column"], f["issue"]) for f in report["flags"]}
    assert ("val", "nulls") in issues
    assert ("*", "duplicates") in issues

    # Cached onto the dataset row.
    from db.models import Dataset
    from db.session import create_db_session

    with create_db_session() as s:
        row = s.get(Dataset, ds)
        assert row.quality_json
        assert json.loads(row.quality_json)["row_count"] == 3


def test_quality_unknown_dataset_404(api_client):
    r = api_client.get("/datasets/nope/quality")
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "NOT_FOUND"


def test_derive_creates_derived_dataset(api_client):
    ds = _upload_sales(api_client).json()["data"]["dataset_id"]
    table = table_name_for(ds)
    sql = f"SELECT region, SUM(revenue) AS total FROM {table} GROUP BY region"

    r = api_client.post(
        f"/datasets/{ds}/derive", json={"sql": sql, "name": "by region"}
    )
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["source_type"] == "derived"
    assert data["parent_dataset_id"] == ds
    assert data["name"] == "by region"
    assert data["row_count"] >= 1
    assert data["column_count"] == 2
    assert {"region", "total"} <= {c["name"] for c in data["columns"]}

    new_id = data["dataset_id"]
    # The derived dataset is a real, fetchable dataset row.
    g = api_client.get(f"/datasets/{new_id}")
    assert g.status_code == 200
    assert g.json()["data"]["dataset_id"] == new_id

    from db.models import Dataset
    from db.session import create_db_session

    with create_db_session() as s:
        assert s.get(Dataset, new_id).source_type == "derived"


def test_derive_rejects_non_select(api_client):
    ds = _upload_sales(api_client).json()["data"]["dataset_id"]
    r = api_client.post(
        f"/datasets/{ds}/derive", json={"sql": "DROP TABLE foo", "name": "x"}
    )
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "BAD_REQUEST"


def test_derive_unknown_dataset_404(api_client):
    r = api_client.post("/datasets/nope/derive", json={"sql": "SELECT 1"})
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "NOT_FOUND"
