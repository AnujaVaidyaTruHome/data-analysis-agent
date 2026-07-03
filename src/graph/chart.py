"""Rule-based chart selection — NO LLM call.

Given a question and a query result (columns + row arrays), pick a sensible
chart spec the frontend ``Chart.tsx`` can render, or ``None`` when a chart would
not help (single scalar, too many/few rows, wrong column shapes, anything
unexpected). This function is defensive: it never raises — it returns ``None``.

Chart spec shape emitted:
    {"type": "bar"|"line"|"pie", "x": <col name>, "y": <col name>,
     "data": [{"x": <label>, "y": <float>}, ...]}
"""

from __future__ import annotations

import re
from datetime import date, datetime

_MIN_ROWS = 2
_MAX_BAR_ROWS = 30
_MAX_PIE_ROWS = 8

_DATE_HINT = re.compile(r"date|time|day|month|year|week|quarter|period", re.IGNORECASE)
_DATE_VALUE = re.compile(r"^\d{4}[-/]\d{1,2}([-/]\d{1,2})?")


def _to_number(value: object) -> float | None:
    """Coerce a cell to float, or None if it isn't numeric."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        cleaned = value.strip().replace(",", "")
        if not cleaned:
            return None
        try:
            return float(cleaned)
        except ValueError:
            return None
    return None


def _looks_like_date(name: str, values: list) -> bool:
    if _DATE_HINT.search(name or ""):
        return True
    for v in values:
        if isinstance(v, (date, datetime)):
            return True
        if isinstance(v, str) and _DATE_VALUE.match(v.strip()):
            return True
    return False


def _clean_y(value: float) -> float:
    """Round to 2 decimals; return an int-valued float cleanly."""
    rounded = round(float(value), 2)
    return rounded


def select_chart(question, result_columns, result_rows) -> dict | None:
    """Pick a chart spec for a 2-column categorical/date + numeric result."""
    try:
        columns = list(result_columns or [])
        rows = [list(r) for r in (result_rows or [])]

        if len(columns) != 2:
            return None

        row_count = len(rows)
        # Single scalar (or trivially small) → no chart.
        if row_count < _MIN_ROWS:
            return None

        col_a_vals = [r[0] for r in rows if len(r) >= 2]
        col_b_vals = [r[1] for r in rows if len(r) >= 2]
        if len(col_a_vals) != row_count or len(col_b_vals) != row_count:
            return None

        a_numeric = [_to_number(v) for v in col_a_vals]
        b_numeric = [_to_number(v) for v in col_b_vals]
        a_is_num = all(n is not None for n in a_numeric)
        b_is_num = all(n is not None for n in b_numeric)

        # Determine which column is the category/axis and which is numeric.
        if b_is_num and not a_is_num:
            cat_idx, num_idx, num_vals = 0, 1, b_numeric
        elif a_is_num and not b_is_num:
            cat_idx, num_idx, num_vals = 1, 0, a_numeric
        else:
            # Both numeric or neither numeric → not a clean cat+num pair.
            return None

        cat_name = columns[cat_idx]
        num_name = columns[num_idx]
        cat_vals = [r[cat_idx] for r in rows]

        data = [
            {"x": cat_vals[i], "y": _clean_y(num_vals[i])}
            for i in range(row_count)
        ]

        # Date/time category with a numeric measure → line chart.
        if _looks_like_date(cat_name, cat_vals):
            return {"type": "line", "x": cat_name, "y": num_name, "data": data}

        if row_count > _MAX_BAR_ROWS:
            return None

        # Small proportion-like slices → pie.
        if (
            row_count <= _MAX_PIE_ROWS
            and all(v >= 0 for v in num_vals)
            and re.search(
                r"share|proportion|percent|distribution|breakdown|split|composition",
                str(question or ""),
                re.IGNORECASE,
            )
        ):
            return {"type": "pie", "x": cat_name, "y": num_name, "data": data}

        return {"type": "bar", "x": cat_name, "y": num_name, "data": data}
    except Exception:  # noqa: BLE001 — chart is best-effort, never fatal
        return None
