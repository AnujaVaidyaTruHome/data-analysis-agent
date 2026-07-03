"""Pure DuckDB analytics engine.

Loads CSV/Excel files into an on-disk DuckDB database (one table per dataset),
profiles them, and runs read-only SQL over the FULL dataset. All heavy compute
stays in DuckDB — full datasets are never materialised in Python memory (pandas
is used only to bridge Excel sheets into DuckDB).

This module depends only on ``config.settings``: no db models, no api code.
Inputs are file paths / table names / SQL strings; outputs are plain
dicts/lists/str so callers can serialise them directly.
"""

from __future__ import annotations

import os
import re
import threading

import duckdb

from config.settings import get_settings

_connections: dict[str, duckdb.DuckDBPyConnection] = {}
_lock = threading.Lock()

_EXCEL_EXTENSIONS = (".xlsx", ".xls", ".xlsm")

# Word-boundary match of any statement that mutates data/schema or is otherwise
# not a pure read. `_` is a regex word char, so identifiers like `update_date`
# or `my_set` do NOT trip these boundaries.
_FORBIDDEN = re.compile(
    r"\b("
    r"insert|update|delete|drop|alter|create|replace|attach|detach|"
    r"copy|pragma|export|import|install|load|set|call|vacuum|truncate|"
    r"grant|revoke|merge|upsert"
    r")\b",
    re.IGNORECASE,
)


def _connection() -> duckdb.DuckDBPyConnection:
    """One shared on-disk connection per resolved ``duckdb_path``."""
    path = get_settings().duckdb_path
    with _lock:
        conn = _connections.get(path)
        if conn is None:
            parent = os.path.dirname(os.path.abspath(path))
            os.makedirs(parent, exist_ok=True)
            conn = duckdb.connect(path)
            _connections[path] = conn
        return conn


def _quote_ident(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _coerce(value: object) -> object:
    """Make a DuckDB scalar JSON-native; dates/decimals/bytes → str."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def table_name_for(dataset_id: str) -> str:
    return f"ds_{dataset_id[:8]}"


def is_read_only_select(sql: str) -> bool:
    """True only for a single read-only ``SELECT`` / ``WITH ... SELECT``.

    Rejects INSERT/UPDATE/DELETE/DDL/PRAGMA, and multiple statements.
    """
    if not sql or not sql.strip():
        return False
    statements = [s for s in sql.strip().split(";") if s.strip()]
    if len(statements) != 1:
        return False
    single = statements[0].strip()
    lowered = single.lower()
    if not (lowered.startswith("select") or lowered.startswith("with")):
        return False
    if _FORBIDDEN.search(single):
        return False
    return True


def _describe(conn: duckdb.DuckDBPyConnection, qname: str) -> list[tuple[str, str]]:
    rows = conn.execute(f"DESCRIBE {qname}").fetchall()
    return [(r[0], r[1]) for r in rows]


def _column_stats(
    conn: duckdb.DuckDBPyConnection, qname: str, columns: list[tuple[str, str]]
) -> list[dict]:
    if not columns:
        return []

    selects: list[str] = []
    for idx, (name, _type) in enumerate(columns):
        col = _quote_ident(name)
        selects.append(f'COUNT(*) - COUNT({col}) AS "null_{idx}"')
        selects.append(f'MIN({col}) AS "min_{idx}"')
        selects.append(f'MAX({col}) AS "max_{idx}"')

    try:
        row = conn.execute(f"SELECT {', '.join(selects)} FROM {qname}").fetchone()
    except (duckdb.Error, Exception):  # noqa: BLE001 — fall back to per-column
        row = None

    result: list[dict] = []
    if row is not None:
        for idx, (name, ctype) in enumerate(columns):
            base = idx * 3
            result.append(
                {
                    "name": name,
                    "type": ctype,
                    "null_count": int(row[base] or 0),
                    "min": _coerce(row[base + 1]),
                    "max": _coerce(row[base + 2]),
                }
            )
        return result

    # Robust fallback: some column type didn't support MIN/MAX in the combined
    # query — compute per column and skip min/max where it isn't supported.
    for name, ctype in columns:
        col = _quote_ident(name)
        null_count = conn.execute(
            f"SELECT COUNT(*) - COUNT({col}) FROM {qname}"
        ).fetchone()[0]
        col_min = col_max = None
        try:
            col_min, col_max = conn.execute(
                f"SELECT MIN({col}), MAX({col}) FROM {qname}"
            ).fetchone()
        except (duckdb.Error, Exception):  # noqa: BLE001
            col_min = col_max = None
        result.append(
            {
                "name": name,
                "type": ctype,
                "null_count": int(null_count or 0),
                "min": _coerce(col_min),
                "max": _coerce(col_max),
            }
        )
    return result


def _sample_rows(
    conn: duckdb.DuckDBPyConnection, qname: str, limit: int
) -> list[dict]:
    cur = conn.execute(f"SELECT * FROM {qname} LIMIT {int(limit)}")
    col_names = [d[0] for d in cur.description]
    rows = cur.fetchall()
    return [{col: _coerce(val) for col, val in zip(col_names, row)} for row in rows]


def _profile(
    conn: duckdb.DuckDBPyConnection,
    table_name: str,
    *,
    include_samples: bool,
    sample_count: int = 5,
) -> dict:
    qname = _quote_ident(table_name)
    row_count = conn.execute(f"SELECT COUNT(*) FROM {qname}").fetchone()[0]
    columns = _describe(conn, qname)
    profile: dict = {
        "row_count": int(row_count),
        "column_count": len(columns),
        "columns": _column_stats(conn, qname, columns),
    }
    if include_samples:
        profile["sample_rows"] = _sample_rows(conn, qname, sample_count)
    return profile


def load_table(file_path: str, table_name: str, sheet: str | None = None) -> dict:
    """Load a CSV or Excel file into DuckDB table ``table_name`` and profile it.

    Uses ``CREATE OR REPLACE TABLE`` in the shared on-disk database. Raises
    ``ValueError`` (human-readable) if the file cannot be parsed/loaded, leaving
    no orphan table behind.
    """
    conn = _connection()
    qname = _quote_ident(table_name)
    ext = os.path.splitext(file_path)[1].lower()
    extra_sheets_present = False

    if not os.path.exists(file_path):
        raise ValueError(f"File not found: {file_path}")
    if os.path.getsize(file_path) == 0:
        raise ValueError(f"File is empty: {file_path}")

    try:
        if ext in _EXCEL_EXTENSIONS:
            import pandas as pd

            workbook = pd.ExcelFile(file_path)
            sheet_names = list(workbook.sheet_names)
            if not sheet_names:
                raise ValueError("Workbook contains no sheets")
            target_sheet = sheet if sheet is not None else sheet_names[0]
            if target_sheet not in sheet_names:
                raise ValueError(f"Sheet not found: {target_sheet!r}")
            extra_sheets_present = len(sheet_names) > 1
            frame = workbook.parse(target_sheet)
            conn.register("__load_df", frame)
            try:
                conn.execute(
                    f"CREATE OR REPLACE TABLE {qname} AS SELECT * FROM __load_df"
                )
            finally:
                conn.unregister("__load_df")
        else:
            conn.execute(
                f"CREATE OR REPLACE TABLE {qname} AS "
                "SELECT * FROM read_csv_auto(?)",
                [file_path],
            )
    except ValueError:
        conn.execute(f"DROP TABLE IF EXISTS {qname}")
        raise
    except Exception as exc:  # noqa: BLE001 — surface a clean, human reason
        conn.execute(f"DROP TABLE IF EXISTS {qname}")
        raise ValueError(f"Could not load {os.path.basename(file_path)}: {exc}") from exc

    profile = _profile(conn, table_name, include_samples=True)
    profile["extra_sheets_present"] = extra_sheets_present
    return profile


def profile_table(table_name: str) -> dict:
    """Profile an existing DuckDB table (used by the agent's ``duckdb_profile``)."""
    conn = _connection()
    profile = _profile(conn, table_name, include_samples=True)
    profile["extra_sheets_present"] = False
    return profile


def execute_read_only(sql: str, table_name: str | None = None) -> dict:
    """Run a validated read-only SELECT over the full dataset in DuckDB.

    Returns ``{"columns": [...], "rows": [[...]], "truncated": bool}`` with rows
    capped to ``settings.result_preview_rows``.
    """
    if not is_read_only_select(sql):
        raise ValueError("not a read-only SELECT")

    conn = _connection()
    limit = get_settings().result_preview_rows
    cur = conn.execute(sql)
    columns = [d[0] for d in cur.description]
    fetched = cur.fetchmany(limit + 1)
    truncated = len(fetched) > limit
    rows = [[_coerce(val) for val in row] for row in fetched[:limit]]
    return {"columns": columns, "rows": rows, "truncated": truncated}


def open_read_only(sql: str, batch_size: int = 2000):
    """Open a validated read-only SELECT for FULL-result streaming.

    Returns ``(columns, row_iterator)`` where ``row_iterator`` yields the ENTIRE
    result set in batches (no ``result_preview_rows`` cap) with each value
    JSON-coerced. Used by the CSV export path to stream truthfully.
    """
    if not is_read_only_select(sql):
        raise ValueError("not a read-only SELECT")

    conn = _connection()
    cur = conn.execute(sql)
    columns = [d[0] for d in cur.description]

    def _rows():
        while True:
            batch = cur.fetchmany(int(batch_size))
            if not batch:
                break
            for row in batch:
                yield [_coerce(val) for val in row]

    return columns, _rows()


def create_table_as(table_name: str, sql: str) -> dict:
    """Materialise a validated read-only SELECT into a new DuckDB table.

    Uses ``CREATE TABLE AS <select>`` (fails if the table already exists) and
    returns the new table's profile. Raises ``ValueError`` if ``sql`` is not a
    single read-only SELECT.
    """
    if not is_read_only_select(sql):
        raise ValueError("not a read-only SELECT")

    conn = _connection()
    qname = _quote_ident(table_name)
    try:
        conn.execute(f"CREATE TABLE {qname} AS {sql}")
    except Exception as exc:  # noqa: BLE001 — surface a clean reason, no orphan
        conn.execute(f"DROP TABLE IF EXISTS {qname}")
        raise ValueError(f"Could not create derived table: {exc}") from exc

    profile = _profile(conn, table_name, include_samples=True)
    profile["extra_sheets_present"] = False
    return profile


def drop_table(table_name: str) -> None:
    """Drop a DuckDB table if it exists (internal lifecycle op, not user SQL).

    Used by dataset deletion. Never raises for a missing table.
    """
    conn = _connection()
    conn.execute(f"DROP TABLE IF EXISTS {_quote_ident(table_name)}")


def schema_summary(table_name: str, sample_rows: int = 5) -> str:
    """Compact human/LLM-readable summary: table, row count, columns, samples."""
    conn = _connection()
    profile = _profile(
        conn, table_name, include_samples=True, sample_count=sample_rows
    )
    lines: list[str] = [
        f"Table: {table_name}",
        f"Rows: {profile['row_count']}",
        f"Columns ({profile['column_count']}):",
    ]
    for col in profile["columns"]:
        lines.append(
            f"  - {col['name']} ({col['type']}): "
            f"nulls={col['null_count']}, min={col['min']}, max={col['max']}"
        )
    samples = profile.get("sample_rows", [])
    if samples:
        lines.append(f"Sample rows (up to {sample_rows}):")
        for sample in samples:
            cells = ", ".join(f"{k}={v}" for k, v in sample.items())
            lines.append(f"  {cells}")
    return "\n".join(lines)


def multi_table_schema_summary(
    table_names: list[str], sample_rows: int = 5
) -> str:
    """Combined schema summary across several DuckDB tables for the planner.

    Concatenates each table's :func:`schema_summary` so the LLM sees the columns,
    types, stats and samples of EVERY selected table and can generate correct
    JOIN/UNION SQL. Preserves the single-table behaviour when given one table.
    """
    if not table_names:
        return ""
    blocks = [schema_summary(name, sample_rows) for name in table_names]
    header = f"{len(table_names)} tables available for JOIN/comparison:\n"
    return header + "\n\n".join(blocks)
