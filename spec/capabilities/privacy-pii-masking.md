# Capability: PII Masking Boundary

_Phase 3. Wires the Phase-1 "PII masking" stub into real functionality._

## What It Does
Auto-detects PII columns in an ingested dataset and masks their sample values before any sample is sent to the LLM, with a user override to confirm or adjust what is masked — so the LLM sees column names, types, and stats plus masked samples, never raw PII.

## Inputs
| Input | Type | Source | Required |
|-------|------|--------|----------|
| dataset_id | string | detection runs at ingest; `GET /datasets/{id}/pii` | yes |
| overrides | JSON (`{column: masked|unmasked}`) | `PUT /datasets/{id}/pii` | no |

## Outputs
| Output | Type | Destination |
|--------|------|-------------|
| pii_report | JSON (per-column: detected_type, masked bool, confidence) | `datasets.pii_json` + `GET /datasets/{id}/pii` |
| masked samples | sample values redacted for flagged columns | anything sent to Gemini |

## External Calls
| System | Operation | On Failure |
|--------|-----------|------------|
| PII detector (rule/regex + heuristics, local) | classify columns (email, phone, name, SSN, address, credit-card) | on uncertainty, default to masked (fail-safe) |

## Business Rules
- Detection is local and deterministic (regex + column-name heuristics) — no data leaves the machine to classify PII.
- **Fail-safe default: mask when unsure.** A sample for a flagged column is redacted (e.g. `j***@***.com`) before it enters any prompt.
- Full-column statistics (counts, distinct, null%) are still computed in DuckDB and may be shared — only raw sample *values* of PII columns are masked.
- The user override is honored on subsequent asks; unmasking is an explicit, logged action.
- Aggregations still run over the real underlying data in DuckDB (masking affects only what the LLM sees, never the computation).

## Success Criteria
- [ ] A dataset with an `email` column has that column auto-flagged and its samples redacted in the prompt sent to Gemini.
- [ ] Unflagged non-PII columns pass through unmasked.
- [ ] A user override to unmask a column is persisted and reflected on the next ask.
- [ ] An aggregate over a masked column still returns the correct full-data value (masking does not corrupt computation).
