"""Ground-truth generator for a large sales CSV.

Streams rows to disk (never holds the full dataset in memory) with the same
columns as ``sample_data/sales.csv`` and RETURNS the exact total revenue, so a
test can assert DuckDB's full-data ``SUM(revenue)`` equals it — proving the
engine computes over every row, not a sample.
"""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta

COLUMNS = ["order_id", "region", "product", "revenue", "order_date"]
REGIONS = ["North", "South", "East", "West"]
PRODUCTS = ["Widget", "Gadget", "Gizmo", "Doohickey"]
_BASE_DATE = date(2024, 1, 1)


def write_sales_csv(path, n_rows: int = 500_000, seed: int = 0) -> float:
    """Write ``n_rows`` of sales data to ``path``; return the exact total revenue.

    Revenue is accumulated in integer cents to avoid float drift, so the returned
    ground-truth total is exact to the cent.
    """
    rng = random.Random(seed)
    total_cents = 0

    with open(path, "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS)
        for order_id in range(1, n_rows + 1):
            region = rng.choice(REGIONS)
            product = rng.choice(PRODUCTS)
            cents = rng.randint(100, 1_000_000)  # $1.00 .. $10,000.00
            total_cents += cents
            revenue = cents / 100
            order_date = _BASE_DATE + timedelta(days=rng.randint(0, 364))
            writer.writerow(
                [order_id, region, product, f"{revenue:.2f}", order_date.isoformat()]
            )

    return round(total_cents / 100, 2)
