# Capability: Multi-Item Analysis (Joins & Multi-Sheet)

_Phase 3. Wires the Phase-1 "multi-file / multi-sheet joins" stub into real functionality._

## What It Does
Lets the user analyse multiple related datasets together — joining or comparing multiple uploaded files, and treating a multi-sheet Excel workbook as a set of related tables — within a single question.

## Inputs
| Input | Type | Source | Required |
|-------|------|--------|----------|
| dataset_ids | string[] | `POST /ask` (multi-dataset) | yes (≥1) |
| question | string | `POST /ask` | yes |
| Excel workbook | multipart file | `POST /datasets` | no (multi-sheet path) |

## Outputs
| Output | Type | Destination |
|--------|------|-------------|
| answer / table / chart | as in [conversational-analysis](conversational-analysis.md) | HTTP response + `runs` |
| per-sheet datasets | one `datasets` row per sheet, linked by workbook | analytics store |

## External Calls
| System | Operation | On Failure |
|--------|-----------|------------|
| DuckDB | multi-table SQL (JOIN/UNION) across the selected tables | route to retry with the join error |
| Gemini | plan/SQL call receives the profiles of ALL selected tables | as in conversational-analysis |

## Business Rules
- A multi-sheet Excel upload creates one DuckDB table (and one `datasets` row) per sheet, grouped by a shared `workbook_id`.
- The plan/SQL prompt includes the schema of every selected table so the LLM can generate correct joins.
- Join keys are inferred by the LLM from column names/types; ambiguous joins trigger the clarification gate ([clarification-and-deepdive](clarification-and-deepdive.md)).

## Success Criteria
- [ ] Two uploaded CSVs (orders + customers) answer a question requiring a join on a shared key.
- [ ] A 3-sheet workbook creates 3 linked datasets, each independently queryable and jointly joinable.
- [ ] A question spanning two tables records join SQL that reproduces the result in DuckDB.
