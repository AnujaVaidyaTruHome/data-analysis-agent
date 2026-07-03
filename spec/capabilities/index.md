# Capabilities Index

> One file per capability. Each describes one discrete thing the agent can do. The **active set** (real, end-to-end) grows phase by phase; capabilities not yet in their phase are present as clearly-labelled UI stubs.

---

## Capabilities in This Project

| Capability | File | Phase | Status |
|-----------|------|-------|--------|
| Dataset Ingestion & Profiling | [dataset-ingestion.md](dataset-ingestion.md) | 1 | Active |
| Conversational Analysis (Plan → Execute → Answer) | [conversational-analysis.md](conversational-analysis.md) | 1 | Active |
| Result Table & Auto-Selected Chart | [result-table-and-chart.md](result-table-and-chart.md) | 2 | Stub → P2 |
| Run History, Recorded Code, Cost & Live Progress | [run-history-and-cost.md](run-history-and-cost.md) | 2 | Stub → P2 |
| Data-Quality Flags & Derived-CSV Export | [data-quality-and-export.md](data-quality-and-export.md) | 2 | Stub → P2 |
| Persistent Sessions & Follow-ups | [persistent-sessions.md](persistent-sessions.md) | 3 | Stub → P3 |
| Dataset Library | [dataset-library.md](dataset-library.md) | 3 | Stub → P3 |
| Multi-Item Analysis (Joins & Multi-Sheet) | [multi-item-analysis.md](multi-item-analysis.md) | 3 | Stub → P3 |
| PII Masking Boundary | [privacy-pii-masking.md](privacy-pii-masking.md) | 3 | Stub → P3 |
| Uncertainty Handling & Deep-Dive Mode | [clarification-and-deepdive.md](clarification-and-deepdive.md) | 3 | Stub → P3 |

## Phase mapping (see [../roadmap.md](../roadmap.md))

- **Phase 1 — Upload → Ask → Answer:** dataset-ingestion, conversational-analysis.
- **Phase 2 — Rich Answers & Trust:** result-table-and-chart, run-history-and-cost, data-quality-and-export.
- **Phase 3 — Sessions, Library, Privacy & Depth:** persistent-sessions, dataset-library, multi-item-analysis, privacy-pii-masking, clarification-and-deepdive.

## How to Add a New Capability

Run `/zero-shot-build [description]`. The spec-writer creates `<name>.md`, updates this index, flags dependencies, and self-reviews fit against the architecture and data model.
