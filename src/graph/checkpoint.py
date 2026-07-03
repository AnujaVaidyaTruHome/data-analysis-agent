"""SqliteSaver checkpointer factory (Phase 3).

The analysis graph is compiled WITH a LangGraph ``SqliteSaver`` persisted to a
local sqlite file under ``data/`` so per-run graph state (including a paused
clarification turn) survives a process restart. A single long-lived saver is
shared across runs; each run is a distinct ``thread_id`` (the ``run_id``).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

from config.settings import get_settings

_saver: SqliteSaver | None = None


def get_checkpointer() -> SqliteSaver:
    """Return the process-wide SqliteSaver, creating it (and its file) on first use."""
    global _saver
    if _saver is None:
        path = Path(get_settings().checkpoint_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        # check_same_thread=False: FastAPI/threaded test clients touch the graph
        # from worker threads; sqlite3 serialises writes internally.
        conn = sqlite3.connect(str(path), check_same_thread=False)
        _saver = SqliteSaver(conn)
        _saver.setup()
    return _saver
