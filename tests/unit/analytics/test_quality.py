"""Unit tests for the pure-DuckDB data-quality analyzer."""

import pathlib

import pytest

from analytics import duckdb_engine
from analytics.duckdb_engine import load_table
from analytics.quality import analyze_quality


@pytest.fixture(autouse=True)
def _isolated_duckdb(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_DUCKDB_PATH", str(tmp_path / "analytics.duckdb"))
    import config.settings as settings_module

    settings_module._settings = None
    duckdb_engine._connections.clear()
    yield
    for conn in duckdb_engine._connections.values():
        conn.close()
    duckdb_engine._connections.clear()


def _write(tmp_path: pathlib.Path, text: str) -> pathlib.Path:
    path = tmp_path / "dq.csv"
    path.write_text(text)
    return path


def test_analyze_quality_flags_nulls_and_duplicates(tmp_path):
    # Row "1,10" appears twice (a fully-duplicate row); `val` has one null.
    csv_text = "id,val\n1,10\n2,\n1,10\n"
    load_table(str(_write(tmp_path, csv_text)), "dq")

    report = analyze_quality("dq")

    assert report["row_count"] == 3
    issues = {(f["column"], f["issue"]): f for f in report["flags"]}

    assert ("val", "nulls") in issues
    assert issues[("val", "nulls")]["count"] == 1

    assert ("*", "duplicates") in issues
    assert issues[("*", "duplicates")]["count"] == 1


def test_analyze_quality_flags_numeric_outlier(tmp_path):
    # A tight cluster plus one extreme value → IQR outlier.
    rows = "\n".join(f"{i},{10 + (i % 3)}" for i in range(1, 20))
    csv_text = "id,val\n" + rows + "\n20,100000\n"
    load_table(str(_write(tmp_path, csv_text)), "dq")

    report = analyze_quality("dq")
    outliers = [f for f in report["flags"] if f["issue"] == "outliers"]
    assert any(f["column"] == "val" and f["count"] >= 1 for f in outliers)


def test_analyze_quality_clean_table_has_no_flags(tmp_path):
    csv_text = "id,val\n1,10\n2,11\n3,12\n"
    load_table(str(_write(tmp_path, csv_text)), "dq")

    report = analyze_quality("dq")
    assert report["row_count"] == 3
    assert report["flags"] == []
