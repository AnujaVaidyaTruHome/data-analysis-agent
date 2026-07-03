"""Phase 3 fixes — the two qa-auditor blockers on the sessions-memory slice.

BLOCKER 1: the streamed ask path (``GET /ask/stream``) must be session-aware and
consistent with ``POST /ask`` — it creates/continues a session, persists the
user + assistant ``messages`` rows, resolves follow-ups against prior-turn
context, and carries ``session_id`` on the terminal SSE payload.

BLOCKER 3: a multi-file JOIN must PII-mask EVERY table before the summary reaches
the LLM — raw PII sample values from any file must never enter the prompt.

Real Gemini (where an answer is asserted) + real DuckDB + real SQLite metadata.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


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


def _stream_terminal(api_client, params) -> dict:
    """Drive ``GET /ask/stream`` and return the terminal ``done`` payload."""
    r = api_client.get("/ask/stream", params=params)
    assert r.status_code == 200, r.text
    terminal: dict | None = None
    for block in r.text.split("\n\n"):
        block = block.strip()
        if not block.startswith("data:"):
            continue
        payload = json.loads(block[len("data:"):].strip())
        if payload.get("done"):
            terminal = payload
    assert terminal is not None, f"no terminal event in stream:\n{r.text}"
    return terminal


_SALES = "region,revenue\nNorth,100\nNorth,50\nSouth,300\nEast,20\n"


# --------------------------------------------------------------------------- #
# BLOCKER 1 — streamed ask is session-aware (follow-up context + persistence)
# --------------------------------------------------------------------------- #


def test_stream_ask_creates_session_and_persists_messages(
    api_client, tmp_path, _require_llm_key
):
    ds = _upload_csv(api_client, tmp_path, "sales.csv", _SALES)

    # First streamed ask (no session_id) → session created, carried on terminal.
    t1 = _stream_terminal(
        api_client,
        {"dataset_id": ds, "question": "What is total revenue for each region?"},
    )
    assert t1["status"] == "completed", t1
    session_id = t1["session_id"]
    assert session_id, t1

    # Follow-up through the SAME stream endpoint refers to "those regions" — only
    # resolvable via the persisted history_context of the prior turn.
    t2 = _stream_terminal(
        api_client,
        {
            "dataset_id": ds,
            "session_id": session_id,
            "question": "Of those regions, which has the highest total? Name it.",
        },
    )
    assert t2["status"] == "completed", t2
    assert t2["session_id"] == session_id, t2
    assert "south" in (t2["answer"] or "").lower(), t2["answer"]

    # Messages persisted: 2 turns x (user + assistant) = 4 rows for this session.
    from db.models import Message
    from db.session import create_db_session

    with create_db_session() as session:
        msgs = (
            session.query(Message)
            .filter(Message.session_id == session_id)
            .order_by(Message.created_at.asc(), Message.id.asc())
            .all()
        )
        roles = [m.role for m in msgs]
        assert roles == ["user", "assistant", "user", "assistant"], roles
        # The user question rows are the real questions (not blanks).
        assert msgs[0].content.startswith("What is total revenue")
        assert msgs[2].content.startswith("Of those regions")
        # Assistant rows are linked to their runs.
        assert msgs[1].run_id and msgs[3].run_id


def test_stream_ask_unknown_dataset_terminal_error(api_client):
    t = _stream_terminal(
        api_client, {"dataset_id": "does-not-exist", "question": "anything?"}
    )
    assert t["status"] == "failed", t
    assert t["error"] == "NOT_FOUND", t


# --------------------------------------------------------------------------- #
# BLOCKER 3 — multi-file JOIN masks PII in EVERY table before the LLM
# --------------------------------------------------------------------------- #

_CUSTOMERS_PII = (
    "customer_id,email,region\n"
    "1,jane.doe@example.com,North\n"
    "2,bob.smith@work.co,South\n"
)
_ORDERS = "customer_id,amount\n1,100\n1,50\n2,300\n"


def test_multi_table_summary_masks_pii(api_client, tmp_path):
    """The rebuilt multi-table summary must not leak raw PII from any file."""
    from db.models import Dataset
    from db.session import create_db_session
    from graph.mask_pii import masked_multi_table_summary

    a = _upload_csv(api_client, tmp_path, "customers.csv", _CUSTOMERS_PII)
    b = _upload_csv(api_client, tmp_path, "orders.csv", _ORDERS)
    # Trigger detection so pii_json is stored for the PII file.
    api_client.get(f"/datasets/{a}/pii")

    with create_db_session() as session:
        ta = session.get(Dataset, a).table_name
        tb = session.get(Dataset, b).table_name

    summary = masked_multi_table_summary([(a, ta), (b, tb)])

    # No raw PII value from the customers file survives into the summary.
    assert "jane.doe@example.com" not in summary
    assert "bob.smith@work.co" not in summary
    # Non-PII data + masking marker present; both tables are represented.
    assert "North" in summary
    assert "PII-masked" in summary
    assert "amount" in summary  # the orders table is in the combined summary


def test_two_file_join_pii_never_in_prompt(api_client, tmp_path, _require_llm_key):
    """Full /ask JOIN path: no raw PII value from any file reaches a built prompt."""
    a = _upload_csv(api_client, tmp_path, "customers.csv", _CUSTOMERS_PII)
    b = _upload_csv(api_client, tmp_path, "orders.csv", _ORDERS)
    api_client.get(f"/datasets/{a}/pii")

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

    import pytest as _pt

    monkeypatch = _pt.MonkeyPatch()
    monkeypatch.setattr(LLMClient, "call_model_usage", spy_usage)
    monkeypatch.setattr(LLMClient, "call_model", spy_plain)
    try:
        r = api_client.post(
            "/ask",
            json={
                "dataset_ids": [a, b],
                "question": (
                    "Join customers and orders on customer_id and report the total "
                    "order amount for customer_id 1."
                ),
            },
        )
        assert r.status_code == 200, r.text
    finally:
        monkeypatch.undo()

    assert captured, "no prompts were built"
    joined = "\n".join(captured)
    assert "jane.doe@example.com" not in joined
    assert "bob.smith@work.co" not in joined
