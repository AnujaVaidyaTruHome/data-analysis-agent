# Data Model

Two stores:
- **SQLite (SQLAlchemy 2.0 + Alembic, `src/db/models.py`)** — all application metadata: datasets, sessions, message history, run history (with recorded analysis code + tokens/cost), daily cost.
- **DuckDB (`data/analytics.duckdb`, `src/analytics/`)** — the actual tabular data: one table per dataset (uploads and derived), queried by the agent. DuckDB tables are **tracked** from SQLite via `datasets.table_name`; DuckDB itself holds no app metadata.

Raw uploaded files are stored under `data/uploads/{dataset_id}/{filename}`. The audit trail is appended to `data/audit/audit.log`.

---

## Storage Technology

SQLite is deliberate: this is a local, single-user tool, so SQLite is the right metadata store; DuckDB is the analytics engine because it runs full-data SQL over millions of rows on-disk without loading them into Python. See [architecture.md](architecture.md) `## Stack`.

## Entities (SQLite)

### `datasets` — Phase 1 (extended in P2/P3)
| Field | Type | Required | Description |
|-------|------|----------|-------------|
| id | Text (uuid) | yes | Primary key |
| name | Text | yes | Display name (defaults to filename) |
| original_filename | Text | yes | As uploaded |
| source_type | Text | yes | `upload` \| `derived` |
| table_name | Text | yes | DuckDB table name (`ds_<id8>`) |
| duckdb_path | Text | yes | Path to analytics db (shared `data/analytics.duckdb`) |
| upload_path | Text | no | Stored raw file (null for derived) |
| row_count | Integer | yes | Full-data count from DuckDB |
| column_count | Integer | yes | |
| columns_json | Text (JSON) | yes | `[{name, type, null_count, min, max}]` profile |
| quality_json | Text (JSON) | no | **P2** data-quality report |
| pii_json | Text (JSON) | no | **P3** PII detection + overrides |
| workbook_id | Text | no | **P3** groups sheets of one Excel workbook |
| parent_dataset_id | Text | no | **P2/P3** FK → datasets.id (derived tables) |
| session_id | Text | no | **P3** FK → sessions.id (attached) |
| created_at | TIMESTAMP | yes | |

### `runs` — Phase 1 (extends the existing skeleton `runs` table)
The skeleton `runs` has `id, status, input_text, output_text, error_message, created_at, updated_at`. Phase 1 migration **adds** the analysis columns.
| Field | Type | Required | Description |
|-------|------|----------|-------------|
| id | Text (uuid) | yes | Primary key (existing) |
| status | Text | yes | `completed` \| `failed` \| `paused`(P3) (existing) |
| dataset_id | Text | no | **add** FK → datasets.id |
| session_id | Text | no | **add** (P3) FK → sessions.id |
| question | Text | no | **add** the user's question |
| plan | Text | no | **add** analysis strategy |
| sql | Text | no | **add** recorded analysis code (retrievable) |
| answer | Text | no | **add** plain-English answer |
| result_json | Text (JSON) | no | **add** result preview (columns + capped rows) |
| chart_spec_json | Text (JSON) | no | **add** (P2) chart selection |
| assumptions_json | Text (JSON) | no | **add** (P3) flagged assumptions |
| tokens_in | Integer | no | **add** (P2) default 0 |
| tokens_out | Integer | no | **add** (P2) default 0 |
| cost_usd | Float | no | **add** (P2) default 0 |
| duration_ms | Integer | no | **add** (P2) |
| attempts | Integer | no | **add** SQL attempts used (default 1) |
| error_message | Text | no | existing |
| created_at / updated_at | TIMESTAMP | yes | existing |

> `input_text` / `output_text` remain for skeleton back-compat but are superseded by `question` / `answer`; new code uses the analysis columns.

### `sessions` — Phase 3
| Field | Type | Required | Description |
|-------|------|----------|-------------|
| id | Text (uuid) | yes | Primary key |
| title | Text | yes | Auto/first-question derived |
| created_at | TIMESTAMP | yes | |
| last_active_at | TIMESTAMP | yes | |

### `messages` — Phase 3
| Field | Type | Required | Description |
|-------|------|----------|-------------|
| id | Text (uuid) | yes | Primary key |
| session_id | Text | yes | FK → sessions.id |
| role | Text | yes | `user` \| `assistant` |
| content | Text | yes | |
| run_id | Text | no | FK → runs.id (assistant turn → run) |
| created_at | TIMESTAMP | yes | |

### `daily_cost` — Phase 2
| Field | Type | Required | Description |
|-------|------|----------|-------------|
| date | Text (YYYY-MM-DD, local) | yes | Primary key |
| query_count | Integer | yes | default 0 |
| tokens_in | Integer | yes | default 0 |
| tokens_out | Integer | yes | default 0 |
| cost_usd | Float | yes | default 0 |

### Relationships

```
sessions 1───* messages *───1 runs *───1 datasets
   │                                         │
   └──────── attach (P3) ────────────────────┘
datasets (derived) *───1 datasets (parent)
datasets (sheet)   *───1 workbook_id (P3)
runs *───1 daily_cost (by date, P2)
```

## Data Lifecycle

- **Dataset:** created on upload (`source_type=upload`) → profiled → queried; derived tables created on save/export (`source_type=derived`, `parent_dataset_id` set). Deletion (P3) drops the DuckDB table + upload files; referencing runs are retained (history immutable).
- **Run:** created per ask (`pending`) → `completed`/`failed`/`paused`(P3); recorded SQL never mutated after finalize.
- **Session (P3):** created on first ask; `last_active_at` bumped each turn; persists across restarts.

## DuckDB tracking

- One shared analytics database file `data/analytics.duckdb`. Each dataset → a table `ds_<id8>` recorded in `datasets.table_name`. Derived tables live in the same file, also registered as `datasets` rows.
- SQLite `datasets` is the index of record; DuckDB is the compute store. A `datasets` row whose DuckDB table is missing is flagged (orphan), not silently ignored.

## Sensitive Data

Raw rows never leave the local machine. Only column profiles/stats and small samples reach the LLM. **Phase 3** adds PII auto-detection + masking (`datasets.pii_json`): flagged column samples are redacted before any prompt is built, with a fail-safe "mask when unsure" default and a user override. Full-column aggregates still compute over real data in DuckDB. No secrets are stored in the DB; the Gemini key lives only in `.env`.

## Alembic Migration Plan

- **`0001_initial`** — existing skeleton `runs` table (present).
- **`0002_phase1_analysis`** (Phase 1) — create `datasets`; batch-`ALTER` `runs` to add analysis columns (`dataset_id, question, plan, sql, answer, result_json, attempts`). Uses SQLAlchemy batch mode for SQLite `ALTER`.
- **`0003_phase2_cost`** (Phase 2) — create `daily_cost`; add `datasets.quality_json`; add `runs.chart_spec_json, tokens_in, tokens_out, cost_usd, duration_ms`.
- **`0004_phase3_sessions`** (Phase 3) — create `sessions`, `messages`; add `datasets.pii_json, workbook_id, session_id, parent_dataset_id`; add `runs.session_id, assumptions_json`.

Gate: `uv run alembic upgrade head` must succeed against the configured SQLite DB before each phase's pytest run.
