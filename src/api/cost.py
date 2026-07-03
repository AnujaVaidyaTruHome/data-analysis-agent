"""Cost endpoint (P2): today's tokens/cost + query count."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from api._common import ok
from db.models import DailyCost
from db.session import get_session

router = APIRouter()


@router.get("/cost/daily")
def get_daily_cost(session: Session = Depends(get_session)) -> dict:
    """Today's running totals. Returns zeros when no cost recorded yet."""
    today = date.today().isoformat()
    row = session.get(DailyCost, today)
    if row is None:
        return ok(
            {
                "date": today,
                "query_count": 0,
                "tokens_in": 0,
                "tokens_out": 0,
                "cost_usd": 0.0,
            }
        )
    return ok(
        {
            "date": row.date,
            "query_count": row.query_count,
            "tokens_in": row.tokens_in,
            "tokens_out": row.tokens_out,
            "cost_usd": row.cost_usd,
        }
    )
