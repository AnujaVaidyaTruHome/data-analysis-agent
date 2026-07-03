import csv
import pathlib
import sys

import pytest

# Make the large-CSV ground-truth generator importable.
_FIXTURES_DIR = pathlib.Path(__file__).resolve().parents[2] / "fixtures"
sys.path.insert(0, str(_FIXTURES_DIR))
from gen_sales import write_sales_csv  # noqa: E402

from analytics import duckdb_engine  # noqa: E402
from analytics.duckdb_engine import (  # noqa: E402
    execute_read_only,
    is_read_only_select,
    load_table,
    schema_summary,
    table_name_for,
)

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
_SAMPLE_CSV = _REPO_ROOT / "sample_data" / "sales.csv"
_SAMPLE_TOTAL = 8000.00


@pytest.fixture(autouse=True)
def _isolated_duckdb(tmp_path, monkeypatch):
    """Point the engine at a per-test on-disk DuckDB file."""
    db_path = tmp_path / "analytics.duckdb"
    monkeypatch.setenv("AGENT_DUCKDB_PATH", str(db_path))
    import config.settings as settings_module

    settings_module._settings = None
    duckdb_engine._connections.clear()
    yield
    for conn in duckdb_engine._connections.values():
        conn.close()
    duckdb_engine._connections.clear()


def _csv_revenue_total(path: pathlib.Path) -> float:
    with open(path, newline="") as handle:
        return round(sum(float(row["revenue"]) for row in csv.DictReader(handle)), 2)


def test_table_name_for_truncates_to_eight_chars():
    assert table_name_for("abcdefgh12345678") == "ds_abcdefgh"


def test_load_sample_csv_profile():
    profile = load_table(str(_SAMPLE_CSV), "sales")

    assert profile["row_count"] == 15
    assert profile["column_count"] == 5
    assert profile["extra_sheets_present"] is False

    names = [c["name"] for c in profile["columns"]]
    assert names == ["order_id", "region", "product", "revenue", "order_date"]

    by_name = {c["name"]: c for c in profile["columns"]}
    assert "int" in by_name["revenue"]["type"].lower() or by_name[
        "revenue"
    ]["type"].upper() in {"DOUBLE", "DECIMAL", "FLOAT"}
    # revenue must be a numeric DuckDB type
    assert any(
        tok in by_name["revenue"]["type"].upper()
        for tok in ("DOUBLE", "DECIMAL", "FLOAT", "INT", "NUMERIC")
    )
    for col in profile["columns"]:
        assert col["null_count"] == 0
        assert "min" in col and "max" in col

    assert profile["sample_rows"]
    assert profile["sample_rows"][0]["region"] == "North"


def test_execute_read_only_full_data_sum_matches_csv():
    load_table(str(_SAMPLE_CSV), "sales")
    result = execute_read_only("SELECT SUM(revenue) AS total FROM sales")

    assert result["columns"] == ["total"]
    assert result["truncated"] is False
    total = result["rows"][0][0]
    assert total == pytest.approx(_SAMPLE_TOTAL, abs=0.01)
    assert total == pytest.approx(_csv_revenue_total(_SAMPLE_CSV), abs=0.01)


def test_full_data_sum_matches_generated_ground_truth(tmp_path):
    big_csv = tmp_path / "big_sales.csv"
    ground_truth = write_sales_csv(big_csv, n_rows=100_000, seed=7)

    profile = load_table(str(big_csv), "big_sales")
    assert profile["row_count"] == 100_000

    result = execute_read_only("SELECT SUM(revenue) AS total FROM big_sales")
    total = result["rows"][0][0]
    # A sample would be off by orders of magnitude; full-data must match exactly.
    assert total == pytest.approx(ground_truth, rel=1e-9)


def test_is_read_only_select_accepts_reads():
    assert is_read_only_select("SELECT * FROM sales") is True
    assert is_read_only_select("select count(*) from sales") is True
    assert (
        is_read_only_select("WITH t AS (SELECT 1 AS x) SELECT x FROM t") is True
    )
    assert is_read_only_select("SELECT * FROM sales;") is True


def test_is_read_only_select_rejects_writes_and_multi_statements():
    assert is_read_only_select("DROP TABLE sales") is False
    assert is_read_only_select("INSERT INTO sales VALUES (1)") is False
    assert is_read_only_select("UPDATE sales SET region = 'X'") is False
    assert is_read_only_select("DELETE FROM sales") is False
    assert is_read_only_select("SELECT 1; DROP TABLE sales") is False
    assert is_read_only_select("PRAGMA table_info('sales')") is False
    assert is_read_only_select("") is False


def test_execute_read_only_rejects_non_select():
    with pytest.raises(ValueError, match="read-only SELECT"):
        execute_read_only("DROP TABLE sales")


def test_execute_read_only_caps_rows_and_flags_truncation(monkeypatch):
    monkeypatch.setenv("AGENT_RESULT_PREVIEW_ROWS", "10")
    import config.settings as settings_module

    settings_module._settings = None

    load_table(str(_SAMPLE_CSV), "sales")
    result = execute_read_only("SELECT * FROM sales")
    assert len(result["rows"]) == 10
    assert result["truncated"] is True


def test_load_table_missing_file_raises_valueerror():
    with pytest.raises(ValueError):
        load_table("/nonexistent/path/does_not_exist.csv", "missing")


def test_load_table_empty_file_raises_valueerror(tmp_path):
    empty = tmp_path / "empty.csv"
    empty.write_text("")
    with pytest.raises(ValueError):
        load_table(str(empty), "empty_tbl")


def test_schema_summary_is_readable_text():
    load_table(str(_SAMPLE_CSV), "sales")
    summary = schema_summary("sales")
    assert "sales" in summary
    assert "revenue" in summary
    assert "Rows: 15" in summary
