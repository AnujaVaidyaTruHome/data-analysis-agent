# Capability: Dataset Library

_Phase 3. Wires the Phase-1 "dataset library" stub into real functionality._

## What It Does
Provides a browsable library of all datasets — both uploads and derived tables — that the user can reuse across sessions: list, preview, attach to a session, and delete.

## Inputs
| Input | Type | Source | Required |
|-------|------|--------|----------|
| — | — | `GET /library` | — |
| dataset_id | string | `GET /library/{id}`, attach, delete | yes (item ops) |
| session_id | string | attach op | yes (attach) |

## Outputs
| Output | Type | Destination |
|--------|------|-------------|
| library list | JSON (id, name, source_type, row_count, column_count, created_at, parent_dataset_id) | `GET /library` |
| attach result | dataset linked to session | `datasets.session_id` / session-dataset link |

## External Calls
| System | Operation | On Failure |
|--------|-----------|------------|
| SQLite | query `datasets`; update links; delete rows | surface error |
| DuckDB + filesystem | drop table + remove upload files on delete | log + continue; mark dataset orphaned if drop fails |

## Business Rules
- Both `upload` and `derived` datasets appear in the library; derived items show their `parent_dataset_id`.
- A library dataset can be attached to any session and reused without re-uploading.
- Deleting a dataset removes its DuckDB table and stored upload files; runs referencing it are retained (history is immutable) but flagged as referencing a deleted dataset.

## Success Criteria
- [ ] `GET /library` lists every upload and derived dataset with correct row/column counts.
- [ ] A dataset created in one session can be attached to and queried from another session.
- [ ] Deleting a dataset removes its DuckDB table and files; the library no longer lists it; prior runs still open.
