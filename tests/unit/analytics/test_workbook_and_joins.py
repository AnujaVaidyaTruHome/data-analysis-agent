"""Multi-sheet workbook ingest, multi-table schema summary, and join tests.

Real DuckDB + isolated SQLite. No LLM required — these validate the engine and
ingest layers that the sessions-memory planner builds on.
"""

import pathlib
import sys

import pytest

_FIXTURES_DIR = pathlib.Path(__file__).resolve().parents[2] / "fixtures"
sys.path.insert(0, str(_FIXTURES_DIR))
from gen_workbook import write_workbook  # noqa: E402

from analytics import duckdb_engine, workbook  # noqa: E402
from analytics.duckdb_engine import (  # noqa: E402
    execute_read_only,
    load_table,
    multi_table_schema_summary,
    table_name_for,
)


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    """Per-test on-disk DuckDB + isolated SQLite metadata store."""
    monkeypatch.setenv("AGENT_DUCKDB_PATH", str(tmp_path / "analytics.duckdb"))
    monkeypatch.setenv("AGENT_DATABASE_URL", f"sqlite:///{tmp_path}/meta.db")

    import config.settings as settings_module

    settings_module._settings = None
    duckdb_engine._connections.clear()

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from db.models import Base
    import db.session as session_module

    engine = create_engine(f"sqlite:///{tmp_path}/meta.db")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(session_module, "_engine", engine)
    monkeypatch.setattr(session_module, "_SessionLocal", factory)

    yield

    for conn in duckdb_engine._connections.values():
        conn.close()
    duckdb_engine._connections.clear()
    engine.dispose()
    settings_module._settings = None


def _make_workbook(tmp_path):
    path = tmp_path / "book.xlsx"
    facts = write_workbook(path)
    return path, facts


# ── Multi-sheet ingest ────────────────────────────────────────────────────


def test_is_multi_sheet_workbook_detection(tmp_path):
    path, _ = _make_workbook(tmp_path)
    assert workbook.is_multi_sheet_workbook(str(path)) is True
    assert workbook.sheet_names(str(path)) == ["orders", "customers"]

    csv_path = tmp_path / "single.csv"
    csv_path.write_text("a,b\n1,2\n")
    assert workbook.is_multi_sheet_workbook(str(csv_path)) is False


def test_ingest_workbook_creates_one_dataset_per_sheet_sharing_workbook_id(tmp_path):
    from db.session import create_db_session
    from config.settings import get_settings

    path, _ = _make_workbook(tmp_path)
    with create_db_session() as session:
        created = workbook.ingest_workbook(
            str(path),
            session=session,
            duckdb_path=get_settings().duckdb_path,
            name="Book",
            upload_path=str(path),
            original_filename="book.xlsx",
        )

        assert len(created) == 2
        workbook_ids = {ds.workbook_id for ds, _ in created}
        assert len(workbook_ids) == 1
        assert next(iter(workbook_ids)) is not None
        names = [ds.name for ds, _ in created]
        assert names == ["Book — orders", "Book — customers"]
        orders_table = created[0][0].table_name

    # Each sheet is an independently queryable DuckDB table.
    res = execute_read_only(f"SELECT COUNT(*) AS n FROM {orders_table}")
    assert res["rows"][0][0] == 4


# ── Multi-table schema summary ────────────────────────────────────────────


def test_multi_table_schema_summary_includes_both_tables_columns(tmp_path):
    path, _ = _make_workbook(tmp_path)
    orders_tbl = table_name_for("orders000")
    customers_tbl = table_name_for("custs0000")
    load_table(str(path), orders_tbl, sheet="orders")
    load_table(str(path), customers_tbl, sheet="customers")

    summary = multi_table_schema_summary([orders_tbl, customers_tbl])

    assert orders_tbl in summary
    assert customers_tbl in summary
    # columns from both tables present
    assert "amount" in summary
    assert "region" in summary
    assert "customer_id" in summary


# ── Two-table JOIN over real DuckDB ───────────────────────────────────────


def test_two_table_join_answers_correctly(tmp_path):
    """The gate assertion: a JOIN across two files answers correctly."""
    path, facts = _make_workbook(tmp_path)
    orders_tbl = table_name_for("orders111")
    customers_tbl = table_name_for("custs1111")
    load_table(str(path), orders_tbl, sheet="orders")
    load_table(str(path), customers_tbl, sheet="customers")

    sql = (
        f"SELECT SUM(o.amount) AS total "
        f"FROM {orders_tbl} o "
        f"JOIN {customers_tbl} c ON o.customer_id = c.customer_id "
        f"WHERE c.region = 'North'"
    )
    assert duckdb_engine.is_read_only_select(sql)
    res = execute_read_only(sql)
    assert res["rows"][0][0] == facts["north_total_amount"] == 225
