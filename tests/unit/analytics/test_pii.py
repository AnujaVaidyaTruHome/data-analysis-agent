"""Unit tests for the local PII detector + sample masker (no LLM, no DB)."""

from analytics import pii


def test_detects_email_and_phone_columns_and_masks_values():
    columns = [
        {"name": "customer_email", "type": "VARCHAR"},
        {"name": "phone", "type": "VARCHAR"},
        {"name": "region", "type": "VARCHAR"},
        {"name": "revenue", "type": "DOUBLE"},
    ]
    sample_rows = [
        {"customer_email": "jane.doe@example.com", "phone": "415-555-0199",
         "region": "North", "revenue": 100.0},
        {"customer_email": "bob@work.co", "phone": "(212) 555-0147",
         "region": "South", "revenue": 250.0},
    ]

    report = pii.detect_pii(columns, sample_rows)
    by_name = {c["name"]: c for c in report["columns"]}

    assert by_name["customer_email"]["detected"] is True
    assert by_name["customer_email"]["masked"] is True
    assert by_name["customer_email"]["pii_type"] == "email"

    assert by_name["phone"]["detected"] is True
    assert by_name["phone"]["masked"] is True
    assert by_name["phone"]["pii_type"] == "phone"

    # Non-PII columns pass through unmasked.
    assert by_name["region"]["detected"] is False
    assert by_name["region"]["masked"] is False
    assert by_name["revenue"]["masked"] is False


def test_mask_sample_redacts_flagged_values_and_removes_raw():
    sample_rows = [
        {"customer_email": "jane.doe@example.com", "region": "North"},
        {"customer_email": "bob@work.co", "region": "South"},
    ]
    masked = pii.mask_sample(sample_rows, {"customer_email"})

    serialized = str(masked)
    # The critical assertion: no raw PII value survives.
    assert "jane.doe@example.com" not in serialized
    assert "bob@work.co" not in serialized
    # Redaction token present; non-PII column untouched.
    assert masked[0]["customer_email"] == pii.REDACTION
    assert masked[0]["region"] == "North"


def test_mask_when_unsure_flags_ambiguous_name_column():
    """Fail-safe: an ambiguous 'name' column is masked even without a value hit."""
    columns = [{"name": "name", "type": "VARCHAR"}]
    sample_rows = [{"name": "Widget"}, {"name": "Gadget"}]  # look like products
    report = pii.detect_pii(columns, sample_rows)
    col = report["columns"][0]
    assert col["masked"] is True  # masked when unsure
    assert col["confidence"] == "low"


def test_apply_overrides_unmasks_and_records_override():
    report = pii.detect_pii(
        [{"name": "email", "type": "VARCHAR"}],
        [{"email": "x@y.com"}],
    )
    assert report["columns"][0]["masked"] is True

    updated = pii.apply_overrides(report, {"email": False})
    col = updated["columns"][0]
    assert col["masked"] is False
    assert col["overridden"] is True
    # Original report is not mutated.
    assert report["columns"][0]["masked"] is True


def test_no_pii_columns_yields_empty_masked_set():
    report = pii.detect_pii(
        [{"name": "region", "type": "VARCHAR"}, {"name": "revenue", "type": "DOUBLE"}],
        [{"region": "North", "revenue": 10.0}],
    )
    assert pii.masked_column_names(report) == set()
