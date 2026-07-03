"""Phase 3 privacy-and-uncertainty slice: mask_pii node, PII API, clarify gate.

Uses real DuckDB (via the app / engine) and the isolated DB + analytics
fixtures. clarify_gate is heuristic on these inputs (no LLM needed); the mask
boundary and PII API never call the LLM.
"""

from pathlib import Path

import pytest

_PII_CSV_TEXT = (
    "customer_email,phone,region,revenue\n"
    "jane.doe@example.com,415-555-0199,North,100.00\n"
    "bob@work.co,(212) 555-0147,South,250.50\n"
    "carol@mail.net,617-555-0110,East,75.25\n"
)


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


def _upload_pii(api_client, tmp_path) -> str:
    csv_path = Path(tmp_path) / "people.csv"
    csv_path.write_text(_PII_CSV_TEXT, encoding="utf-8")
    r = api_client.post(
        "/datasets",
        files={"file": ("people.csv", csv_path.read_bytes(), "text/csv")},
    )
    assert r.status_code == 200, r.text
    return r.json()["data"]["dataset_id"]


# --------------------------------------------------------------------------- #
# PII API
# --------------------------------------------------------------------------- #


def test_pii_get_returns_report_and_flags_email(api_client, tmp_path):
    dataset_id = _upload_pii(api_client, tmp_path)
    r = api_client.get(f"/datasets/{dataset_id}/pii")
    assert r.status_code == 200, r.text
    report = r.json()["data"]
    by_name = {c["name"]: c for c in report["columns"]}
    assert by_name["customer_email"]["masked"] is True
    assert by_name["phone"]["masked"] is True
    assert by_name["region"]["masked"] is False


def test_pii_put_override_persists_and_reflected_on_next_get(api_client, tmp_path):
    dataset_id = _upload_pii(api_client, tmp_path)
    # Baseline: email masked.
    api_client.get(f"/datasets/{dataset_id}/pii")

    r = api_client.put(
        f"/datasets/{dataset_id}/pii",
        json={"overrides": {"customer_email": False}},
    )
    assert r.status_code == 200, r.text
    updated = {c["name"]: c for c in r.json()["data"]["columns"]}
    assert updated["customer_email"]["masked"] is False
    assert updated["customer_email"]["overridden"] is True

    # Persisted: next GET reflects the override.
    r2 = api_client.get(f"/datasets/{dataset_id}/pii")
    again = {c["name"]: c for c in r2.json()["data"]["columns"]}
    assert again["customer_email"]["masked"] is False


def test_pii_unknown_dataset_404(api_client):
    r = api_client.get("/datasets/does-not-exist/pii")
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "NOT_FOUND"


# --------------------------------------------------------------------------- #
# mask_pii node — the critical privacy assertion
# --------------------------------------------------------------------------- #


def test_mask_pii_node_redacts_pii_before_prompt(api_client, tmp_path):
    from analytics import duckdb_engine
    from db.models import Dataset
    from db.session import create_db_session
    from graph.mask_pii import mask_pii

    dataset_id = _upload_pii(api_client, tmp_path)
    # Trigger auto-detection so pii_json is stored.
    api_client.get(f"/datasets/{dataset_id}/pii")

    with create_db_session() as session:
        table_name = session.get(Dataset, dataset_id).table_name

    state = {
        "run_id": "test-run",
        "dataset_id": dataset_id,
        "table_name": table_name,
        "schema_summary": duckdb_engine.schema_summary(table_name),
    }
    out = mask_pii(state)
    summary = out["schema_summary"]

    # No raw PII sample value survives into the summary the LLM will see.
    assert "jane.doe@example.com" not in summary
    assert "bob@work.co" not in summary
    assert "415-555-0199" not in summary
    assert "carol@mail.net" not in summary
    # Non-PII data still present + masking marker shown.
    assert "North" in summary
    assert "PII-masked" in summary


def test_mask_pii_node_noop_when_no_pii(api_client, tmp_path):
    """A dataset with no PII columns leaves the summary untouched (no-op)."""
    from analytics import duckdb_engine
    from db.models import Dataset
    from db.session import create_db_session
    from graph.mask_pii import mask_pii

    csv_path = Path(tmp_path) / "sales.csv"
    csv_path.write_text(
        "region,product,revenue\nNorth,Widget,10\nSouth,Gadget,20\n", encoding="utf-8"
    )
    r = api_client.post(
        "/datasets",
        files={"file": ("sales.csv", csv_path.read_bytes(), "text/csv")},
    )
    dataset_id = r.json()["data"]["dataset_id"]

    with create_db_session() as session:
        table_name = session.get(Dataset, dataset_id).table_name

    state = {
        "dataset_id": dataset_id,
        "table_name": table_name,
        "schema_summary": duckdb_engine.schema_summary(table_name),
    }
    out = mask_pii(state)
    # No PII → node returns no summary override.
    assert out == {}


# --------------------------------------------------------------------------- #
# clarify_gate
# --------------------------------------------------------------------------- #


def test_clarify_gate_pauses_on_ambiguous_question():
    from graph.clarify import clarify_gate

    state = {"question": "show me the top ones", "schema_summary": "Rows: 15"}
    out = clarify_gate(state)
    assert out.get("status") == "paused"
    assert out.get("needs_clarification")
    assert out["needs_clarification"]["question"]
    assert out["needs_clarification"]["reason"]


def test_clarify_gate_proceeds_on_clear_question():
    from graph.clarify import clarify_gate

    state = {
        "question": "What is the total revenue across all regions?",
        "schema_summary": "Rows: 15",
    }
    out = clarify_gate(state)
    assert "needs_clarification" not in out
    assert out.get("status") != "paused"


def test_clarify_gate_expensive_scan_pauses():
    from graph.clarify import clarify_gate

    state = {
        "question": "What is the average revenue by region and product each day?",
        "schema_summary": "Table: t\nRows: 9000000\nColumns (3):",
    }
    out = clarify_gate(state)
    assert out.get("status") == "paused"
    assert "threshold" in out["needs_clarification"]["reason"].lower()


# --------------------------------------------------------------------------- #
# deep_dive — bounded multi-angle analysis (real Gemini + real DuckDB)
# --------------------------------------------------------------------------- #


def test_deep_dive_runs_multiple_angles(api_client, tmp_path, _require_llm_key):
    from analytics import duckdb_engine
    from db.models import Dataset
    from db.session import create_db_session
    from graph.deep_dive import deep_dive

    csv_path = Path(tmp_path) / "sales.csv"
    rows = "\n".join(
        f"{i},{'North South East West'.split()[i % 4]},"
        f"{'Widget Gadget Gizmo'.split()[i % 3]},{(i + 1) * 10}"
        for i in range(30)
    )
    csv_path.write_text("order_id,region,product,revenue\n" + rows + "\n", encoding="utf-8")
    r = api_client.post(
        "/datasets",
        files={"file": ("sales.csv", csv_path.read_bytes(), "text/csv")},
    )
    dataset_id = r.json()["data"]["dataset_id"]

    with create_db_session() as session:
        table_name = session.get(Dataset, dataset_id).table_name

    state = {
        "run_id": "test-deep",
        "deep_dive": True,
        "table_name": table_name,
        "question": "How does revenue break down across the data?",
        "schema_summary": duckdb_engine.schema_summary(table_name),
        "answer": "Total revenue is computed over all orders.",
    }
    out = deep_dive(state)
    angles = [a for a in out.get("assumptions", []) if a.startswith("Deep-dive angle")]
    assert len(angles) >= 2, out
    assert out.get("answer")


def test_deep_dive_noop_when_disabled():
    from graph.deep_dive import deep_dive

    assert deep_dive({"deep_dive": False, "table_name": "t"}) == {}
