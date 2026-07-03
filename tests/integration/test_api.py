"""HTTP-level tests for /datasets + /ask against real Gemini (TestClient).

Asserts on response CONTENT, not just status. Uses conftest ``_isolated_db`` +
``api_client`` plus a per-test isolated DuckDB / uploads / audit path.
"""

from pathlib import Path

import pytest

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


def test_dataset_upload_and_profile(api_client):
    """Upload profiles the CSV; GET returns the stored profile."""
    r = _upload_sales(api_client)
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["row_count"] == 15
    col_names = [c["name"] for c in data["columns"]]
    assert "revenue" in col_names
    dataset_id = data["dataset_id"]

    r2 = api_client.get(f"/datasets/{dataset_id}")
    assert r2.status_code == 200
    prof = r2.json()["data"]
    assert prof["dataset_id"] == dataset_id
    assert prof["row_count"] == 15


def test_ingest_path_green_without_llm(api_client):
    """The full ingest path (upload -> profile -> store -> GET) proves out with
    NO Gemini call: a real DuckDB load of sample_data/sales.csv yields 15 rows,
    a `revenue` column, and GET returns the stored profile shape."""
    r = _upload_sales(api_client)
    assert r.status_code == 200, r.text
    data = r.json()["data"]

    assert data["row_count"] == 15
    assert data["column_count"] == len(data["columns"])
    assert data["column_count"] >= 5
    col_names = [c["name"] for c in data["columns"]]
    assert "revenue" in col_names
    assert {"order_id", "region", "product", "order_date"} <= set(col_names)
    for col in data["columns"]:
        assert {"name", "type", "null_count"} <= set(col)
    assert isinstance(data["sample_rows"], list)

    dataset_id = data["dataset_id"]
    g = api_client.get(f"/datasets/{dataset_id}")
    assert g.status_code == 200, g.text
    prof = g.json()["data"]
    assert prof["dataset_id"] == dataset_id
    assert prof["row_count"] == 15
    assert "revenue" in [c["name"] for c in prof["columns"]]


def test_get_dataset_not_found(api_client):
    r = api_client.get("/datasets/does-not-exist")
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "NOT_FOUND"


def test_upload_missing_file_rejected(api_client):
    r = api_client.post("/datasets", data={"name": "no-file"})
    # FastAPI returns 422 when the required multipart field is absent.
    assert r.status_code in (400, 422)


@pytest.mark.usefixtures("_require_llm_key")
def test_ask_full_flow(api_client):
    """Upload -> ask total revenue -> answer mentions 8000 -> run detail records it."""
    dataset_id = _upload_sales(api_client).json()["data"]["dataset_id"]

    r = api_client.post(
        "/ask",
        json={"dataset_id": dataset_id, "question": "What is the total revenue?"},
    )
    assert r.status_code == 200, r.text
    body = r.json()["data"]
    assert body["status"] == "completed", body.get("error")
    assert body["answer"] and "8000" in body["answer"].replace(",", "").replace(" ", "")
    assert body["sql"] and "select" in body["sql"].lower()
    assert "columns" in body["result"] and "rows" in body["result"]
    assert len(body["result"]["columns"]) >= 1

    run_id = body["run_id"]
    r2 = api_client.get(f"/runs/{run_id}")
    assert r2.status_code == 200
    detail = r2.json()["data"]
    assert detail["sql"] == body["sql"]
    assert detail["plan"] == body["plan"]
    assert detail["answer"] == body["answer"]
    assert detail["question"] == "What is the total revenue?"


def test_ask_unknown_dataset_404(api_client):
    """Unknown dataset short-circuits with 404 before any LLM call."""
    r = api_client.post(
        "/ask", json={"dataset_id": "nope", "question": "total revenue?"}
    )
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "NOT_FOUND"


def test_get_run_not_found(api_client):
    """Unknown run id -> 404 NOT_FOUND (no LLM involved)."""
    r = api_client.get("/runs/does-not-exist")
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "NOT_FOUND"


def test_get_run_detail_records_analysis_fields(api_client):
    """GET /runs/{id} returns the recorded analysis contract — proven WITHOUT
    Gemini by persisting a completed run directly, then reading it back."""
    import json

    from db.models import RunRow
    from db.session import create_db_session

    with create_db_session() as s:
        run = RunRow(
            status="completed",
            dataset_id="ds-123",
            question="What is the total revenue?",
            plan="Sum the revenue column.",
            sql="SELECT SUM(revenue) AS total FROM t",
            answer="The total revenue is 8000.",
            result_json=json.dumps({"columns": ["total"], "rows": [[8000]]}),
            attempts=1,
        )
        s.add(run)
        s.flush()
        run_id = run.id

    r = api_client.get(f"/runs/{run_id}")
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["run_id"] == run_id
    assert d["status"] == "completed"
    assert d["question"] == "What is the total revenue?"
    assert d["plan"] == "Sum the revenue column."
    assert d["sql"] == "SELECT SUM(revenue) AS total FROM t"
    assert d["answer"] == "The total revenue is 8000."
    assert d["result"] == {"columns": ["total"], "rows": [[8000]]}
    assert d["attempts"] == 1
    assert d["created_at"]
