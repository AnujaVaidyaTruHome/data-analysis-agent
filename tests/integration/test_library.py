"""HTTP-level tests for the Phase-3 dataset library + multi-sheet upload.

Real DuckDB + isolated SQLite; no Gemini required. Uses conftest ``api_client``
plus a per-test isolated DuckDB / uploads path.
"""

import pathlib
import sys
from pathlib import Path

import pytest

_FIXTURES_DIR = pathlib.Path(__file__).resolve().parents[1] / "fixtures"
sys.path.insert(0, str(_FIXTURES_DIR))
from gen_workbook import write_workbook  # noqa: E402

from analytics.duckdb_engine import table_name_for  # noqa: E402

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


def _upload_workbook(api_client, tmp_path):
    path = tmp_path / "book.xlsx"
    write_workbook(path)
    with path.open("rb") as fh:
        return api_client.post(
            "/datasets",
            files={
                "file": (
                    "book.xlsx",
                    fh.read(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )


# ── Multi-sheet upload ─────────────────────────────────────────────────────


def test_multi_sheet_upload_creates_dataset_per_sheet(api_client, tmp_path):
    r = _upload_workbook(api_client, tmp_path)
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["extra_sheets_present"] is True
    assert data["workbook_id"]
    assert len(data["datasets"]) == 2
    workbook_ids = {d["workbook_id"] for d in data["datasets"]}
    assert workbook_ids == {data["workbook_id"]}

    # Both sheet datasets are listed in the library.
    lib = api_client.get("/library").json()["data"]
    lib_ids = {item["dataset_id"] for item in lib}
    for d in data["datasets"]:
        assert d["dataset_id"] in lib_ids


# ── Library list ───────────────────────────────────────────────────────────


def test_library_lists_uploads_and_derived_newest_first(api_client):
    up = _upload_sales(api_client).json()["data"]
    ds = up["dataset_id"]
    table = table_name_for(ds)
    der = api_client.post(
        f"/datasets/{ds}/derive",
        json={
            "sql": f"SELECT region, SUM(revenue) AS total FROM {table} GROUP BY region",
            "name": "by region",
        },
    ).json()["data"]

    r = api_client.get("/library")
    assert r.status_code == 200, r.text
    items = r.json()["data"]
    by_id = {i["dataset_id"]: i for i in items}
    assert ds in by_id and der["dataset_id"] in by_id
    assert by_id[ds]["source_type"] == "upload"
    assert by_id[der["dataset_id"]]["source_type"] == "derived"
    assert by_id[der["dataset_id"]]["parent_dataset_id"] == ds
    # newest first: derived (created after) appears before the upload
    order = [i["dataset_id"] for i in items]
    assert order.index(der["dataset_id"]) < order.index(ds)


def test_library_item_returns_full_profile(api_client):
    ds = _upload_sales(api_client).json()["data"]["dataset_id"]
    r = api_client.get(f"/library/{ds}")
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["dataset_id"] == ds
    assert data["row_count"] == 15
    assert {c["name"] for c in data["columns"]} >= {"region", "revenue"}


def test_library_item_unknown_404(api_client):
    r = api_client.get("/library/nope")
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "NOT_FOUND"


# ── Derive persists parent_dataset_id ─────────────────────────────────────


def test_derive_persists_parent_dataset_id(api_client):
    ds = _upload_sales(api_client).json()["data"]["dataset_id"]
    table = table_name_for(ds)
    der = api_client.post(
        f"/datasets/{ds}/derive",
        json={"sql": f"SELECT region FROM {table} GROUP BY region", "name": "regions"},
    ).json()["data"]

    from db.models import Dataset
    from db.session import create_db_session

    with create_db_session() as s:
        row = s.get(Dataset, der["dataset_id"])
        assert row.parent_dataset_id == ds


# ── Attach to session ──────────────────────────────────────────────────────


def _make_session() -> str:
    from db.models import Session as SessionRow
    from db.session import create_db_session

    with create_db_session() as s:
        sess = SessionRow(title="test session")
        s.add(sess)
        s.flush()
        return sess.id


def test_attach_sets_session_id(api_client):
    ds = _upload_sales(api_client).json()["data"]["dataset_id"]
    sid = _make_session()

    r = api_client.post(f"/library/{ds}/attach", json={"session_id": sid})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["session_id"] == sid

    from db.models import Dataset
    from db.session import create_db_session

    with create_db_session() as s:
        assert s.get(Dataset, ds).session_id == sid


def test_attach_unknown_dataset_404(api_client):
    sid = _make_session()
    r = api_client.post("/library/nope/attach", json={"session_id": sid})
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "NOT_FOUND"


def test_attach_unknown_session_404(api_client):
    ds = _upload_sales(api_client).json()["data"]["dataset_id"]
    r = api_client.post(f"/library/{ds}/attach", json={"session_id": "nope"})
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "NOT_FOUND"


# ── Delete ─────────────────────────────────────────────────────────────────


def test_delete_drops_table_and_removes_from_library(api_client):
    ds = _upload_sales(api_client).json()["data"]["dataset_id"]
    table = table_name_for(ds)

    # Create a referencing run — it must survive the delete (history immutable).
    from db.models import RunRow
    from db.session import create_db_session

    with create_db_session() as s:
        run = RunRow(status="completed", dataset_id=ds, question="q", answer="a")
        s.add(run)
        s.flush()
        run_id = run.id

    r = api_client.delete(f"/datasets/{ds}")
    assert r.status_code == 200, r.text
    assert r.json()["data"]["deleted"] is True

    # Gone from the library.
    lib_ids = {i["dataset_id"] for i in api_client.get("/library").json()["data"]}
    assert ds not in lib_ids

    # DuckDB table dropped.
    from analytics import duckdb_engine

    with pytest.raises(Exception):
        duckdb_engine.execute_read_only(f"SELECT * FROM {table}")

    # Referencing run retained.
    with create_db_session() as s:
        assert s.get(RunRow, run_id) is not None


def test_delete_unknown_dataset_404(api_client):
    r = api_client.delete("/datasets/nope")
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "NOT_FOUND"
