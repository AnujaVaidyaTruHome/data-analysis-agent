# Capability: Dataset Ingestion & Profiling

_Active in Phase 1 (single CSV / single-sheet Excel). Multi-sheet workbooks and multi-file joins are extended in Phase 3 — see [multi-item-analysis](multi-item-analysis.md)._

## What It Does
Accepts an uploaded CSV or Excel file, loads it into the on-disk DuckDB analytics database as a queryable table, and profiles it (columns, types, row/column counts, per-column null counts, and a tiny sample) so the agent and the user can see the shape of the data.

## Inputs
| Input | Type | Source | Required |
|-------|------|--------|----------|
| file | multipart file (`.csv`, `.xlsx`, `.xls`) | `POST /datasets` upload | yes |
| name | string (defaults to filename) | form field | no |

## Outputs
| Output | Type | Destination |
|--------|------|-------------|
| dataset_id | string (uuid) | HTTP response + `datasets` table |
| profile | JSON (columns, types, row_count, column_count, null_counts, sample_rows) | HTTP response + `datasets.columns_json` |
| DuckDB table | on-disk table in `data/analytics.duckdb` | analytics engine |
| stored upload | file under `data/uploads/{dataset_id}/{filename}` | local disk |

## External Calls
| System | Operation | On Failure |
|--------|-----------|------------|
| Local filesystem | write uploaded bytes | return 400 with reason; no DB row created |
| DuckDB | `read_csv_auto` / load Excel sheet → `CREATE TABLE`; `DESCRIBE`, `COUNT(*)`, null/min/max aggregates | return 422 "could not parse file"; delete partial table + upload |

## Business Rules
- No LLM call is made during ingestion — profiling is pure DuckDB SQL.
- Raw rows never leave the local server. Only the profile (column names, types, stats) plus a small sample (default 5 rows, `AGENT_SAMPLE_ROWS`) are ever surfaced.
- Row counts and column stats are computed over the **full** file via DuckDB aggregates, never estimated from a sample.
- Files above `AGENT_MAX_UPLOAD_MB` (default 512) are rejected before load.
- Each dataset gets a stable DuckDB table name `ds_<dataset_id-first8>`; recorded in `datasets.table_name`.
- Excel: Phase 1 loads the **first sheet only** and flags in the profile that other sheets exist (full multi-sheet handling is Phase 3).

## Success Criteria
- [ ] Uploading a 500k-row CSV returns a profile whose `row_count` equals the true row count (verified against a known fixture), not a sampled estimate.
- [ ] The profile lists every column with a correct DuckDB type and a per-column null count.
- [ ] A malformed / non-tabular file returns HTTP 422 with a human-readable reason and leaves no orphan DuckDB table.
- [ ] After upload, the DuckDB table is queryable by the analysis loop using `datasets.table_name`.
- [ ] Uploading a single-sheet `.xlsx` produces the same profile shape as a CSV.
