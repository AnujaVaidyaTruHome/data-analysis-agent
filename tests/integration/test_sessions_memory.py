"""Phase 3 sessions-memory slice — the phase GATE assertions.

Real Gemini (AGENT_GEMINI_API_KEY) + real DuckDB + real SQLite metadata.
Covers: multi-turn follow-up context, session survival across a simulated
process restart, multi-file JOIN through /ask, ambiguous->pause->resume, PII
never leaking into a built prompt, and deep-dive enrichment.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

pytestmark = pytest.mark.usefixtures("_require_llm_key")


@pytest.fixture(autouse=True)
def _isolated_analytics(tmp_path, monkeypatch):
    """Isolate DuckDB / uploads / audit; reset settings + connections."""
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


def _upload_csv(api_client, tmp_path, name: str, text: str) -> str:
    path = Path(tmp_path) / name
    path.write_text(text, encoding="utf-8")
    r = api_client.post(
        "/datasets", files={"file": (name, path.read_bytes(), "text/csv")}
    )
    assert r.status_code == 200, r.text
    return r.json()["data"]["dataset_id"]


_SALES = (
    "region,revenue\n"
    "North,100\n"
    "North,50\n"
    "South,300\n"
    "East,20\n"
)


# --------------------------------------------------------------------------- #
# 1) Follow-up uses prior-turn context
# --------------------------------------------------------------------------- #


def test_followup_resolves_against_prior_turn(api_client, tmp_path):
    ds = _upload_csv(api_client, tmp_path, "sales.csv", _SALES)

    r1 = api_client.post(
        "/ask",
        json={"dataset_id": ds, "question": "What is total revenue for each region?"},
    )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()["data"]
    assert d1["status"] == "completed", d1
    session_id = d1["session_id"]
    assert session_id

    # Follow-up refers to "those regions" — only resolvable via history_context.
    r2 = api_client.post(
        "/ask",
        json={
            "dataset_id": ds,
            "session_id": session_id,
            "question": "Of those regions, which has the highest total? Name it.",
        },
    )
    assert r2.status_code == 200, r2.text
    d2 = r2.json()["data"]
    assert d2["status"] == "completed", d2
    assert d2["session_id"] == session_id
    # South has the highest total (300) in the data.
    assert "south" in (d2["answer"] or "").lower(), d2["answer"]


# --------------------------------------------------------------------------- #
# 2) Session survives a simulated process restart (+ paused resume after reload)
# --------------------------------------------------------------------------- #


def test_session_and_paused_run_survive_restart(api_client, _isolated_db, tmp_path):
    ds = _upload_csv(api_client, tmp_path, "sales.csv", _SALES)

    r1 = api_client.post(
        "/ask",
        json={"dataset_id": ds, "question": "What is the total revenue overall?"},
    )
    d1 = r1.json()["data"]
    assert d1["status"] == "completed", d1
    session_id = d1["session_id"]

    # An ambiguous question pauses at the clarification gate.
    r2 = api_client.post(
        "/ask",
        json={"dataset_id": ds, "session_id": session_id, "question": "show me the top"},
    )
    d2 = r2.json()["data"]
    assert d2["status"] == "paused", d2
    assert d2["needs_clarification"], d2
    paused_run_id = d2["run_id"]

    # --- simulate a process restart: open a FRESH engine on the SAME db file ---
    db_path = _isolated_db.url.database
    fresh_engine = create_engine(f"sqlite:///{db_path}")
    Fresh = sessionmaker(bind=fresh_engine)
    from db.models import Message, RunRow, Session as SessionRow

    with Fresh() as s:
        reloaded = s.get(SessionRow, session_id)
        assert reloaded is not None, "session did not persist across restart"
        msgs = s.query(Message).filter(Message.session_id == session_id).all()
        # 2 turns x (user+assistant) = 4 messages.
        assert len(msgs) == 4, [m.role for m in msgs]
        paused = s.get(RunRow, paused_run_id)
        assert paused is not None and paused.status == "paused"
    fresh_engine.dispose()

    # The checkpointer file also persisted this run's graph state.
    from graph.checkpoint import get_checkpointer

    saver = get_checkpointer()
    tup = saver.get_tuple({"configurable": {"thread_id": paused_run_id}})
    assert tup is not None, "checkpointer did not persist the paused run's state"

    # Resume the paused run to a real answer.
    r3 = api_client.post(
        "/ask/clarify",
        json={"run_id": paused_run_id, "answer": "Top region by total revenue, just 1."},
    )
    assert r3.status_code == 200, r3.text
    d3 = r3.json()["data"]
    assert d3["status"] == "completed", d3
    assert d3["answer"]


# --------------------------------------------------------------------------- #
# 3) Two-file JOIN through the full /ask path
# --------------------------------------------------------------------------- #

_CUSTOMERS = (
    "customer_id,name,region\n"
    "1,Acme,North\n"
    "2,Globex,South\n"
)
_ORDERS = (
    "customer_id,amount\n"
    "1,100\n"
    "1,50\n"
    "2,300\n"
)


def test_two_file_join(api_client, tmp_path):
    a = _upload_csv(api_client, tmp_path, "customers.csv", _CUSTOMERS)
    b = _upload_csv(api_client, tmp_path, "orders.csv", _ORDERS)

    r = api_client.post(
        "/ask",
        json={
            "dataset_ids": [a, b],
            "question": (
                "Join customers and orders on customer_id and report the total "
                "order amount for the customer named Acme."
            ),
        },
    )
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["status"] == "completed", d
    # Acme = orders 100 + 50 = 150.
    assert "150" in (d["answer"] or ""), d["answer"]


# --------------------------------------------------------------------------- #
# 4) Ambiguous question pauses, then resumes to a real answer
# --------------------------------------------------------------------------- #


def test_ambiguous_pauses_then_resumes(api_client, tmp_path):
    ds = _upload_csv(api_client, tmp_path, "sales.csv", _SALES)

    r1 = api_client.post(
        "/ask", json={"dataset_id": ds, "question": "show me the best ones"}
    )
    d1 = r1.json()["data"]
    assert d1["status"] == "paused", d1
    assert d1["needs_clarification"]["question"]

    r2 = api_client.post(
        "/ask/clarify",
        json={
            "run_id": d1["run_id"],
            "answer": "The regions with the highest total revenue.",
        },
    )
    d2 = r2.json()["data"]
    assert d2["status"] == "completed", d2
    assert "south" in (d2["answer"] or "").lower(), d2["answer"]


# --------------------------------------------------------------------------- #
# 5) PII never enters a built prompt (real LLM, spy that records-then-forwards)
# --------------------------------------------------------------------------- #

_PII = (
    "email,region,revenue\n"
    "jane.doe@example.com,North,100\n"
    "bob.smith@work.co,South,300\n"
)


def test_pii_value_never_in_prompt(api_client, tmp_path, monkeypatch):
    ds = _upload_csv(api_client, tmp_path, "people.csv", _PII)

    captured: list[str] = []
    from llm.client import LLMClient

    real_usage = LLMClient.call_model_usage
    real_plain = LLMClient.call_model

    def spy_usage(self, prompt, system=None, **kw):
        captured.append(prompt)
        if system:
            captured.append(system)
        return real_usage(self, prompt, system=system, **kw)

    def spy_plain(self, prompt, system=None, **kw):
        captured.append(prompt)
        if system:
            captured.append(system)
        return real_plain(self, prompt, system=system, **kw)

    monkeypatch.setattr(LLMClient, "call_model_usage", spy_usage)
    monkeypatch.setattr(LLMClient, "call_model", spy_plain)

    r = api_client.post(
        "/ask",
        json={"dataset_id": ds, "question": "What is total revenue by region?"},
    )
    assert r.status_code == 200, r.text
    assert captured, "no prompts were built"
    joined = "\n".join(captured)
    assert "jane.doe@example.com" not in joined
    assert "bob.smith@work.co" not in joined


# --------------------------------------------------------------------------- #
# 6) deep_dive=true yields an enriched, multi-angle answer
# --------------------------------------------------------------------------- #


def test_deep_dive_enriches_answer(api_client, tmp_path):
    ds = _upload_csv(api_client, tmp_path, "sales.csv", _SALES)

    r = api_client.post(
        "/ask",
        json={
            "dataset_id": ds,
            "question": "Analyse revenue by region.",
            "deep_dive": True,
        },
    )
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["status"] == "completed", d
    assert d["answer"]
    # deep_dive records one assumption per analysed angle.
    assert any("angle" in a.lower() for a in (d["assumptions"] or [])), d["assumptions"]
