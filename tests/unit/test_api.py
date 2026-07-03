"""API contract tests — no LLM key required, the graph is not invoked."""


def test_health(api_client):
    r = api_client.get("/health")
    assert r.status_code == 200
    assert r.json()["data"]["status"] == "ok"


def test_get_run_not_found(api_client):
    r = api_client.get("/runs/nonexistent-id")
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "NOT_FOUND"


def test_get_dataset_not_found(api_client):
    r = api_client.get("/datasets/nonexistent-id")
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "NOT_FOUND"


def test_ask_unknown_dataset_returns_404(api_client):
    """Unknown dataset short-circuits with 404 before invoking the agent."""
    r = api_client.post(
        "/ask", json={"dataset_id": "missing", "question": "total?"}
    )
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "NOT_FOUND"


def test_ask_missing_body_rejected(api_client):
    r = api_client.post("/ask", json={})
    assert r.status_code == 422


def test_old_transform_post_runs_removed(api_client):
    """The deprecated transform POST /runs slot is gone (replaced by /ask)."""
    r = api_client.post("/runs", json={"input_text": "hi"})
    assert r.status_code in (404, 405)
