"""Token -> USD accounting and the per-day cost roll-up.

Pricing is expressed in USD per 1,000,000 tokens. Rates are approximate list
prices; the default covers any model not explicitly listed so accounting never
silently drops to zero for an unknown model.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from db.models import DailyCost

# USD per 1,000,000 tokens: (input_rate, output_rate)
_PRICING: dict[str, tuple[float, float]] = {
    "gemini-2.5-flash": (0.075, 0.30),
    "gemini-1.5-flash": (0.075, 0.30),
    "gemini-2.5-pro": (1.25, 5.00),
    "claude-sonnet-4-6": (3.00, 15.00),
}
_DEFAULT_RATE = (0.075, 0.30)  # cheap-flash default


def usd_for(tokens_in: int, tokens_out: int, model: str) -> float:
    """USD cost for a call given token counts and the model name."""
    in_rate, out_rate = _PRICING.get(model or "", _DEFAULT_RATE)
    cost = (tokens_in or 0) / 1_000_000 * in_rate + (tokens_out or 0) / 1_000_000 * out_rate
    return round(cost, 8)


def record_daily_cost(
    session: Session, *, tokens_in: int, tokens_out: int, cost_usd: float
) -> DailyCost:
    """Upsert today's ``daily_cost`` row, incrementing counts additively.

    Uses the local date (``date.today()``) as the primary key. Increments
    ``query_count`` by 1 and adds the tokens/cost of this one call.
    """
    today = date.today().isoformat()
    row = session.get(DailyCost, today)
    if row is None:
        row = DailyCost(
            date=today,
            query_count=1,
            tokens_in=int(tokens_in or 0),
            tokens_out=int(tokens_out or 0),
            cost_usd=float(cost_usd or 0.0),
        )
        session.add(row)
    else:
        row.query_count = (row.query_count or 0) + 1
        row.tokens_in = (row.tokens_in or 0) + int(tokens_in or 0)
        row.tokens_out = (row.tokens_out or 0) + int(tokens_out or 0)
        row.cost_usd = (row.cost_usd or 0.0) + float(cost_usd or 0.0)
    return row
