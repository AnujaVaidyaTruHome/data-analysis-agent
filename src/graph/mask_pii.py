"""PII masking boundary node (Phase 3).

Sits BETWEEN ``profile_dataset`` and ``plan_and_generate_sql``. It reads the
dataset's stored ``pii_json`` (detection merged with any user overrides), and
rewrites ``state["schema_summary"]`` so sample values (and min/max previews) of
flagged columns are redacted BEFORE the summary reaches any LLM call.

Fail-safe: if ``pii_json`` is not yet stored, detection runs here so an
un-reviewed dataset is still protected. No-op-safe when no PII is flagged (the
existing summary passes through unchanged).

Standard LangGraph node signature: ``mask_pii(state) -> dict``.
"""

from __future__ import annotations

import json
import time
from functools import wraps

from analytics import duckdb_engine, pii
from graph.state import AgentState
from observability.events import get_logger

_log = get_logger("graph")


def _node(fn):
    """Local mirror of nodes._node: time it, one trace line, capture fatals."""

    @wraps(fn)
    def wrapper(state: AgentState) -> dict:
        start = time.perf_counter()
        run_id = state.get("run_id")
        try:
            result = fn(state) or {}
        except Exception as exc:  # noqa: BLE001 — fatal → route to handle_error
            _log.error("node.error", node=fn.__name__, run_id=run_id, error=str(exc))
            return {"error": str(exc)}
        _log.info(
            "node",
            node=fn.__name__,
            run_id=run_id,
            latency_ms=round((time.perf_counter() - start) * 1000, 1),
        )
        return result

    return wrapper


def _load_pii_report(dataset_id: str, table_name: str) -> dict | None:
    """Return the merged PII report for a dataset (stored, else freshly detected)."""
    from db.models import Dataset
    from db.session import create_db_session

    with create_db_session() as session:
        dataset = session.get(Dataset, dataset_id)
        if dataset is None:
            return None
        if dataset.pii_json:
            try:
                return json.loads(dataset.pii_json)
            except (json.JSONDecodeError, TypeError):
                pass
        columns = json.loads(dataset.columns_json) if dataset.columns_json else []

    # No stored report — detect locally (fail-safe protection for un-reviewed data).
    try:
        profile = duckdb_engine.profile_table(table_name)
        sample_rows = profile.get("sample_rows", [])
    except Exception:  # noqa: BLE001 — detection is best-effort; name heuristics still run
        sample_rows = []
    return pii.detect_pii(columns, sample_rows)


def _masked_schema_summary(table_name: str, masked_columns: set[str]) -> str:
    """Rebuild the compact schema summary with flagged columns redacted.

    Mirrors ``duckdb_engine.schema_summary`` formatting, but the sample values AND
    the min/max previews of masked columns are replaced with ``***`` so no raw
    PII value can enter a prompt.
    """
    profile = duckdb_engine.profile_table(table_name)
    row_count = profile.get("row_count", 0)
    columns = profile.get("columns", [])

    lines: list[str] = [
        f"Table: {table_name}",
        f"Rows: {row_count}",
        f"Columns ({len(columns)}):",
    ]
    for col in columns:
        name = col.get("name")
        is_masked = name in masked_columns
        col_min = pii.REDACTION if is_masked else col.get("min")
        col_max = pii.REDACTION if is_masked else col.get("max")
        tag = " [PII-masked]" if is_masked else ""
        lines.append(
            f"  - {name} ({col.get('type')}): "
            f"nulls={col.get('null_count')}, min={col_min}, max={col_max}{tag}"
        )

    samples = pii.mask_sample(profile.get("sample_rows", []), masked_columns)
    if samples:
        lines.append("Sample rows (up to 5):")
        for sample in samples:
            cells = ", ".join(f"{k}={v}" for k, v in sample.items())
            lines.append(f"  {cells}")
    return "\n".join(lines)


def masked_multi_table_summary(
    scope: list[tuple[str, str]], sample_rows: int = 5
) -> str:
    """PII-masked combined schema summary across several tables for the planner.

    ``scope`` is an ordered list of ``(dataset_id, table_name)`` pairs. EVERY
    table is masked per-table using its persisted ``pii_json`` (or fresh, fail-safe
    detection when unreviewed) BEFORE the summary reaches any LLM — so a JOIN
    where one file has a PII column never leaks raw PII sample values. Column
    names/types/stats are preserved; only raw PII sample VALUES are redacted.
    """
    if not scope:
        return ""
    blocks: list[str] = []
    for dataset_id, table_name in scope:
        report = _load_pii_report(dataset_id, table_name)
        masked_columns = pii.masked_column_names(report)
        if masked_columns:
            blocks.append(_masked_schema_summary(table_name, masked_columns))
        else:
            blocks.append(duckdb_engine.schema_summary(table_name, sample_rows))
    header = f"{len(scope)} tables available for JOIN/comparison:\n"
    return header + "\n\n".join(blocks)


@_node
def mask_pii(state: AgentState) -> dict:
    """Redact PII sample values in ``schema_summary`` before the LLM boundary."""
    dataset_id = state.get("dataset_id")
    table_name = state.get("table_name")
    if not dataset_id or not table_name:
        # profile_dataset hasn't populated the table yet — nothing to mask.
        return {}

    report = _load_pii_report(dataset_id, table_name)
    masked_columns = pii.masked_column_names(report)
    if not masked_columns:
        # No PII flagged — no-op, keep the existing summary untouched.
        return {}

    summary = _masked_schema_summary(table_name, masked_columns)
    _log.info(
        "pii.masked",
        run_id=state.get("run_id"),
        dataset_id=dataset_id,
        masked_columns=sorted(masked_columns),
    )
    return {"schema_summary": summary}
