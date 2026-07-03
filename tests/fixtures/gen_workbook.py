"""Generate a small 2-sheet Excel workbook fixture for multi-sheet/join tests.

Sheet ``orders``   : order_id, customer_id, amount
Sheet ``customers``: customer_id, name, region

The two sheets share ``customer_id`` so a JOIN across the resulting DuckDB
tables is meaningful. ``write_workbook`` returns the exact ground-truth total
amount for customer ``c1`` (region North) so a join test can assert it.
"""

from __future__ import annotations


def write_workbook(path) -> dict:
    """Write the 2-sheet workbook to ``path``; return ground-truth facts."""
    import pandas as pd

    orders = pd.DataFrame(
        {
            "order_id": [1, 2, 3, 4],
            "customer_id": ["c1", "c2", "c1", "c3"],
            "amount": [100, 200, 50, 75],
        }
    )
    customers = pd.DataFrame(
        {
            "customer_id": ["c1", "c2", "c3"],
            "name": ["Alice", "Bob", "Carol"],
            "region": ["North", "South", "North"],
        }
    )
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        orders.to_excel(writer, sheet_name="orders", index=False)
        customers.to_excel(writer, sheet_name="customers", index=False)

    return {
        "sheet_names": ["orders", "customers"],
        # North-region total amount = c1 (100 + 50) + c3 (75) = 225
        "north_total_amount": 225,
    }
