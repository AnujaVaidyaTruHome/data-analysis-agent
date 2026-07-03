"""Pure DuckDB data-quality analysis (P2).

Mirrors ``duckdb_engine`` style: inputs are table names, outputs are plain
dicts. All checks run full-data in DuckDB — nothing is materialised in Python.
Every per-column check is wrapped defensively so one bad column type never
fails the whole report.
"""

from __future__ import annotations

import duckdb

from analytics.duckdb_engine import _connection, _describe, _quote_ident

# DuckDB type tokens we treat as numeric for outlier detection.
_NUMERIC_TOKENS = (
    "TINYINT",
    "SMALLINT",
    "INTEGER",
    "INT",
    "BIGINT",
    "HUGEINT",
    "DOUBLE",
    "FLOAT",
    "REAL",
    "DECIMAL",
    "NUMERIC",
)


def _is_numeric(ctype: str) -> bool:
    upper = ctype.upper()
    return any(tok in upper for tok in _NUMERIC_TOKENS)


def analyze_quality(table_name: str) -> dict:
    """Return ``{"flags": [...], "row_count": int}`` for a DuckDB table.

    Flags detect: nulls per column, fully-duplicate rows, and numeric outliers
    (values beyond Q1-1.5*IQR / Q3+1.5*IQR). Each flag is
    ``{"column", "issue", "detail", "count"}``.
    """
    conn = _connection()
    qname = _quote_ident(table_name)

    row_count = int(conn.execute(f"SELECT COUNT(*) FROM {qname}").fetchone()[0])
    columns = _describe(conn, qname)
    flags: list[dict] = []

    # Nulls per column.
    for name, _ctype in columns:
        col = _quote_ident(name)
        try:
            nulls = conn.execute(
                f"SELECT COUNT(*) - COUNT({col}) FROM {qname}"
            ).fetchone()[0]
            nulls = int(nulls or 0)
            if nulls > 0:
                flags.append(
                    {
                        "column": name,
                        "issue": "nulls",
                        "detail": f"{nulls} null value(s)",
                        "count": nulls,
                    }
                )
        except (duckdb.Error, Exception):  # noqa: BLE001 — skip bad column
            continue

    # Fully-duplicate rows.
    try:
        distinct = int(
            conn.execute(
                f"SELECT COUNT(*) FROM (SELECT DISTINCT * FROM {qname})"
            ).fetchone()[0]
        )
        dupes = row_count - distinct
        if dupes > 0:
            flags.append(
                {
                    "column": "*",
                    "issue": "duplicates",
                    "detail": f"{dupes} fully-duplicate row(s)",
                    "count": dupes,
                }
            )
    except (duckdb.Error, Exception):  # noqa: BLE001 — duplicates check optional
        pass

    # Numeric outliers via IQR.
    for name, ctype in columns:
        if not _is_numeric(ctype):
            continue
        col = _quote_ident(name)
        try:
            outliers = conn.execute(
                f"""
                WITH bounds AS (
                    SELECT
                        quantile_cont({col}, 0.25) AS q1,
                        quantile_cont({col}, 0.75) AS q3
                    FROM {qname}
                    WHERE {col} IS NOT NULL
                )
                SELECT COUNT(*)
                FROM {qname}, bounds
                WHERE {col} IS NOT NULL
                  AND (
                    {col} < bounds.q1 - 1.5 * (bounds.q3 - bounds.q1)
                    OR {col} > bounds.q3 + 1.5 * (bounds.q3 - bounds.q1)
                  )
                """
            ).fetchone()[0]
            outliers = int(outliers or 0)
            if outliers > 0:
                flags.append(
                    {
                        "column": name,
                        "issue": "outliers",
                        "detail": f"{outliers} value(s) beyond 1.5*IQR",
                        "count": outliers,
                    }
                )
        except (duckdb.Error, Exception):  # noqa: BLE001 — skip bad column
            continue

    return {"flags": flags, "row_count": row_count}
