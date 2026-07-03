"""Unit tests for rule-based chart selection (no LLM, no DB)."""

from graph.chart import select_chart


def test_bar_for_category_and_revenue():
    spec = select_chart(
        "Revenue by region",
        ["region", "revenue"],
        [["North", 8000.0], ["South", 6500.0], ["East", 4200.0]],
    )
    assert spec is not None
    assert spec["type"] == "bar"
    assert spec["x"] == "region"
    assert spec["y"] == "revenue"
    assert spec["data"][0] == {"x": "North", "y": 8000.0}


def test_none_for_single_scalar():
    assert select_chart("What is the total revenue?", ["total"], [[8000.0]]) is None


def test_line_for_date_and_numeric():
    spec = select_chart(
        "Revenue over time",
        ["order_date", "revenue"],
        [["2024-01-01", 100.0], ["2024-02-01", 220.0], ["2024-03-01", 180.0]],
    )
    assert spec is not None
    assert spec["type"] == "line"
    assert spec["x"] == "order_date"


def test_none_for_three_columns():
    assert (
        select_chart(
            "x", ["a", "b", "c"], [["p", 1, 2], ["q", 3, 4]]
        )
        is None
    )


def test_none_for_two_numeric_columns():
    assert select_chart("x", ["a", "b"], [[1, 2], [3, 4]]) is None


def test_pie_for_proportion_question():
    spec = select_chart(
        "What is the share breakdown by category?",
        ["category", "count"],
        [["A", 10.0], ["B", 20.0], ["C", 5.0]],
    )
    assert spec is not None
    assert spec["type"] == "pie"


def test_defensive_never_raises_on_garbage():
    assert select_chart(None, None, None) is None
    assert select_chart("x", ["a", "b"], [["only-one-col"]]) is None
