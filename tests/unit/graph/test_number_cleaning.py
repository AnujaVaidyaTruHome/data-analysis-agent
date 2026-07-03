"""Unit tests for the summarize number-cleaning helpers."""

from graph.nodes import _clean_number, _clean_preview_rows


def test_float_tail_rounds_to_whole():
    assert _clean_number(7999.999999999999) == 8000
    assert isinstance(_clean_number(7999.999999999999), int)


def test_float_tail_rounds_to_two_decimals():
    assert _clean_number(2347.2999999999997) == 2347.3


def test_integers_and_strings_pass_through():
    assert _clean_number(42) == 42
    assert _clean_number("North") == "North"
    assert _clean_number(True) is True


def test_preview_rows_cleaned():
    rows = [["North", 7999.999999999999], ["South", 2347.2999999999997]]
    cleaned = _clean_preview_rows(rows)
    assert cleaned == [["North", 8000], ["South", 2347.3]]
