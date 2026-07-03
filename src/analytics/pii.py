"""Local, deterministic PII detection + sample masking (Phase 3).

No data leaves the machine to classify PII: detection is pure regex + column-name
heuristics. The design bias is **fail-safe — mask when unsure**: any column that
looks like PII (by name or by a matching sample value) is flagged ``masked=True``
by default, and the caller may override.

The LLM must NEVER receive raw PII values. ``mask_sample`` redacts flagged
column values; the mask-boundary node rebuilds the schema summary from masked
samples before any prompt is constructed.

This module depends on nothing but the standard library — no DB, no API, no LLM.
Inputs are plain column dicts / sample dicts; outputs are plain dicts/lists.
"""

from __future__ import annotations

import re

REDACTION = "***"

# --------------------------------------------------------------------------- #
# Value regexes (matched against sample values)
# --------------------------------------------------------------------------- #
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_CREDIT_CARD_RE = re.compile(r"\b(?:\d[ -]?){13,16}\b")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?\d{1,2}[\s.\-]?)?\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]?\d{4}(?!\d)"
)
_ADDRESS_RE = re.compile(
    r"\b\d+\s+[\w.\s]+?\b"
    r"(street|st|avenue|ave|road|rd|boulevard|blvd|lane|ln|drive|dr|court|ct|way)\b",
    re.IGNORECASE,
)

# Ordered so a more specific pattern wins over a looser one.
_VALUE_MATCHERS: list[tuple[str, re.Pattern]] = [
    ("email", _EMAIL_RE),
    ("ssn", _SSN_RE),
    ("address", _ADDRESS_RE),
    ("credit_card", _CREDIT_CARD_RE),
    ("phone", _PHONE_RE),
]

# --------------------------------------------------------------------------- #
# Column-name heuristics -> (pii_type, confidence)
# High-confidence tokens strongly imply PII; "weak" tokens are ambiguous and
# trigger the mask-when-unsure fail-safe (masked, but low confidence).
# --------------------------------------------------------------------------- #
_NAME_HEURISTICS: list[tuple[re.Pattern, str, str]] = [
    (re.compile(r"e[\s_\-]?mail", re.I), "email", "high"),
    (re.compile(r"\bssn\b|social[\s_\-]?security", re.I), "ssn", "high"),
    (re.compile(r"credit[\s_\-]?card|card[\s_\-]?(no|num|number)|\bccnum\b|\bcc\b", re.I),
     "credit_card", "high"),
    (re.compile(r"phone|mobile|\btel\b|telephone|\bfax\b", re.I), "phone", "high"),
    (re.compile(r"first[\s_\-]?name|last[\s_\-]?name|full[\s_\-]?name|"
                r"customer[\s_\-]?name|contact[\s_\-]?name|person", re.I),
     "person_name", "high"),
    (re.compile(r"street|address|\baddr\b|postcode|post[\s_\-]?code|zip[\s_\-]?code", re.I),
     "address", "high"),
    # Weak / ambiguous — mask-when-unsure (could be a product name, etc.)
    (re.compile(r"\bname\b|\bcontact\b", re.I), "person_name", "low"),
]


def _detect_by_name(column_name: str) -> tuple[str | None, str]:
    for pattern, pii_type, confidence in _NAME_HEURISTICS:
        if pattern.search(column_name or ""):
            return pii_type, confidence
    return None, "none"


def _detect_by_value(sample_values: list) -> tuple[str | None, str]:
    for pii_type, matcher in _VALUE_MATCHERS:
        for value in sample_values:
            if value is None:
                continue
            if matcher.search(str(value)):
                return pii_type, "high"
    return None, "none"


def detect_pii(columns: list[dict], sample_rows: list[dict] | None = None) -> dict:
    """Detect PII columns from column metadata + a small sample.

    ``columns`` is ``[{"name", "type", ...}]`` (extra keys ignored).
    ``sample_rows`` is a list of ``{column_name: value}`` dicts.

    Returns a structured, override-mergeable report::

        {"version": 1, "columns": [
            {"name", "pii_type", "detected": bool, "masked": bool,
             "confidence": "high"|"low"|"none", "overridden": False}
        ]}

    Fail-safe: any detected column defaults to ``masked=True``.
    """
    sample_rows = sample_rows or []
    report_columns: list[dict] = []

    for col in columns:
        name = col.get("name") if isinstance(col, dict) else str(col)
        values = [row.get(name) for row in sample_rows if isinstance(row, dict)]

        name_type, name_conf = _detect_by_name(name or "")
        value_type, value_conf = _detect_by_value(values)

        # A matching sample value is the strongest signal; else the name heuristic.
        if value_type is not None:
            pii_type, confidence = value_type, "high"
        elif name_type is not None:
            pii_type, confidence = name_type, name_conf
        else:
            pii_type, confidence = None, "none"

        detected = pii_type is not None
        report_columns.append(
            {
                "name": name,
                "pii_type": pii_type,
                "detected": detected,
                "masked": detected,  # fail-safe: mask when detected/unsure
                "confidence": confidence,
                "overridden": False,
            }
        )

    return {"version": 1, "columns": report_columns}


def masked_column_names(report: dict | None) -> set[str]:
    """Set of column names currently flagged for masking in a report."""
    if not report:
        return set()
    return {
        c["name"]
        for c in report.get("columns", [])
        if c.get("masked") and c.get("name")
    }


def apply_overrides(report: dict, overrides: dict[str, bool]) -> dict:
    """Return a new report with user ``{column: masked_bool}`` overrides applied.

    Unmasking (``False``) or forcing a mask (``True``) is an explicit, recorded
    action — the affected column is marked ``overridden=True``. Columns not in
    ``overrides`` are unchanged.
    """
    overrides = overrides or {}
    columns = []
    for col in report.get("columns", []):
        new_col = dict(col)
        if new_col.get("name") in overrides:
            new_col["masked"] = bool(overrides[new_col["name"]])
            new_col["overridden"] = True
        columns.append(new_col)
    return {"version": report.get("version", 1), "columns": columns}


def _redact(value: object) -> object:
    """Redact a single value. ``None`` stays ``None`` (a null is not PII)."""
    if value is None:
        return None
    return REDACTION


def mask_sample(sample_rows: list[dict], masked_columns) -> list[dict]:
    """Return a copy of ``sample_rows`` with ``masked_columns`` values redacted.

    Raw values of flagged columns are replaced with ``***`` so no raw PII value
    can survive into anything the LLM sees. Non-flagged columns pass through.
    """
    masked_set = set(masked_columns or [])
    out: list[dict] = []
    for row in sample_rows or []:
        if not isinstance(row, dict):
            out.append(row)
            continue
        out.append(
            {k: (_redact(v) if k in masked_set else v) for k, v in row.items()}
        )
    return out
