"""Unit tests for token->USD accounting and the daily_cost upsert."""

from sqlalchemy.orm import Session

from db.models import DailyCost
from observability.cost import record_daily_cost, usd_for


def test_usd_for_gemini_flash():
    # 1M input @ $0.075, 1M output @ $0.30 => 0.375
    assert usd_for(1_000_000, 1_000_000, "gemini-2.5-flash") == 0.375
    assert usd_for(0, 0, "gemini-2.5-flash") == 0.0


def test_usd_for_unknown_model_uses_default():
    assert usd_for(1_000_000, 0, "some-unknown-model") == 0.075


def test_record_daily_cost_inserts_then_increments(_isolated_db):
    with Session(_isolated_db) as s:
        record_daily_cost(s, tokens_in=100, tokens_out=50, cost_usd=0.01)
        s.commit()
        rows = s.query(DailyCost).all()
        assert len(rows) == 1
        row = rows[0]
        assert row.query_count == 1
        assert row.tokens_in == 100
        assert row.tokens_out == 50
        assert abs(row.cost_usd - 0.01) < 1e-9

        record_daily_cost(s, tokens_in=200, tokens_out=25, cost_usd=0.02)
        s.commit()
        row = s.get(DailyCost, row.date)
        assert row.query_count == 2
        assert row.tokens_in == 300
        assert row.tokens_out == 75
        assert abs(row.cost_usd - 0.03) < 1e-9
