# Capability: Data-Quality Flags & Derived-CSV Export

_Phase 2. Wires the Phase-1 "data-quality flags" and "download cleaned/derived CSV" stubs into real functionality._

## What It Does
Proactively scans an ingested dataset for quality issues (nulls, duplicates, outliers, constant/weird columns) and surfaces them, and lets the user download the result of any analysis — or a cleaned/derived version of a dataset — as a CSV, registering derived tables back into the analytics store.

## Inputs
| Input | Type | Source | Required |
|-------|------|--------|----------|
| dataset_id | string | profiling / `GET /datasets/{id}/quality` | yes (quality) |
| run_id | string | `GET /runs/{id}/export.csv` | yes (export result) |

## Outputs
| Output | Type | Destination |
|--------|------|-------------|
| quality_report | JSON (per-column: null_pct, duplicate_row_count, outlier_count, constant flag, notes) | `GET /datasets/{id}/quality` + `datasets.quality_json` |
| exported CSV | file download (streamed from DuckDB) | `GET /runs/{id}/export.csv` |
| derived dataset | new `datasets` row (`source_type = derived`, `parent_dataset_id` set) + DuckDB table | analytics store |

## External Calls
| System | Operation | On Failure |
|--------|-----------|------------|
| DuckDB | null/duplicate/outlier aggregates (IQR for numeric outliers); `COPY (…) TO … (FORMAT CSV)` for export | 500 with reason; no partial derived table left registered |

## Business Rules
- Quality checks run in DuckDB over the full dataset (streaming), never over a Python-side sample.
- Outliers use a documented rule (values beyond 1.5×IQR) so results are explainable and testable.
- Exporting a run result streams straight from DuckDB — large results never materialise fully in Python memory.
- A saved derived table becomes a first-class dataset reusable across sessions (feeds [dataset-library](dataset-library.md)).

## Success Criteria
- [ ] A dataset with a column that is 30% null reports `null_pct ≈ 0.30` for that column.
- [ ] Injected exact-duplicate rows are counted in `duplicate_row_count`.
- [ ] `GET /runs/{id}/export.csv` downloads a CSV whose row count matches the full query result (not the preview cap).
- [ ] Saving a derived table creates a `datasets` row with `source_type = derived` and a working DuckDB table.
