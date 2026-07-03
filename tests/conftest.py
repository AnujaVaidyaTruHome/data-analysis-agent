import pytest


@pytest.fixture(autouse=True)
def _reset_settings_singleton():
    import config.settings as m
    m._settings = None
    yield
    m._settings = None


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from db.models import Base
    import db.session as session_module

    engine = create_engine(f"sqlite:///{tmp_path}/test.db")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(session_module, "_engine", engine)
    monkeypatch.setattr(session_module, "_SessionLocal", factory)
    monkeypatch.setattr(session_module, "init_db", lambda: None)
    yield engine
    engine.dispose()


# Substrings that mark a transport/network block (e.g. a corporate proxy or a
# MITM TLS interception) rather than a genuine provider/API error. Only these
# cause a clean SKIP; any other failure is a real bug and must surface.
_TRANSPORT_MARKERS = (
    "certificate_verify",
    "certificate verify",
    "zscaler",
    "sslerror",
    "ssl:",
    "ssl error",
    "connection",
    "failed to establish",
    "timed out",
    "timeout",
    "getaddrinfo",
    "max retries",
    "temporary failure",
    "name resolution",
    "proxy",
    "unreachable",
    "network is unreachable",
)

# Session-wide cached reachability verdict so the probe runs at most once.
_LLM_REACHABLE: bool | None = None


def _probe_llm_reachable() -> bool:
    """One tiny REAL call to the configured provider.

    Returns ``False`` ONLY when the failure looks like a transport/network block
    (so guarded real-provider tests SKIP cleanly on a network that blocks the
    provider — e.g. a proxy returning a block page or MITM TLS error). Returns
    ``True`` on success OR on a non-transport error, so a genuine provider/API
    bug still surfaces through the real test instead of being masked by a skip.
    """
    from llm.client import LLMClient

    try:
        LLMClient().call_model("ping", system="Reply with the single word: pong")
        return True
    except Exception as exc:  # noqa: BLE001 — classify network-block vs real bug
        msg = str(exc).lower()
        return not any(marker in msg for marker in _TRANSPORT_MARKERS)


@pytest.fixture
def _require_llm_key():
    """Guard real-provider tests: skip when no key is set, or when the provider
    is blocked on this network (probed once, cached for the session)."""
    global _LLM_REACHABLE
    from config.settings import get_settings

    s = get_settings()
    if not s.anthropic_api_key and not s.gemini_api_key:
        pytest.skip("No LLM key set in .env (AGENT_ANTHROPIC_API_KEY or AGENT_GEMINI_API_KEY)")

    if _LLM_REACHABLE is None:
        _LLM_REACHABLE = _probe_llm_reachable()
    if not _LLM_REACHABLE:
        pytest.skip(
            "LLM provider unreachable on this network (transport/proxy block) "
            "— skipping real-provider test; it runs where the provider is reachable"
        )


@pytest.fixture
def api_client(_isolated_db):
    """FastAPI test client with isolated DB."""
    from fastapi.testclient import TestClient
    from api import app
    with TestClient(app) as client:
        yield client
