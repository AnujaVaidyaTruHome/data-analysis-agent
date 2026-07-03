# Capability: Result Table & Auto-Selected Chart

_Phase 2. Wires the Phase-1 "result table" and "interactive chart" UI stubs into real functionality._

## What It Does
Returns the analysis result as a structured table AND auto-selects an appropriate interactive chart type (bar / line / scatter / none) from the result shape, so the user sees prose + table + visual together in the answer-first view.

## Inputs
| Input | Type | Source | Required |
|-------|------|--------|----------|
| result rows/columns | JSON | `execute_sql` node output (in `AgentState`) | yes |
| question | string | run context | yes |

## Outputs
| Output | Type | Destination |
|--------|------|-------------|
| result_table | JSON (columns, typed rows) | HTTP response + `runs.result_json` |
| chart_spec | JSON (`{type, x, y, series}` or `{type: "none"}`) | HTTP response + `runs.chart_spec_json` |

## External Calls
| System | Operation | On Failure |
|--------|-----------|------------|
| (rule-based) chart selector | pick chart from column types + cardinality; no LLM call | fall back to `{type: "none"}` and show table only |

## Business Rules
- Chart selection is **rule-based** (deterministic, zero extra LLM cost): 1 categorical + 1 numeric → bar; time/ordered + numeric → line; 2 numerics → scatter; otherwise none.
- The table is the source of truth; the chart is a view over the same result rows.
- Result table is capped for display (`AGENT_RESULT_PREVIEW_ROWS`); full result is available via CSV export ([data-quality-and-export](data-quality-and-export.md)).

## Success Criteria
- [ ] A group-by query (category → count) renders a bar chart with correct axes.
- [ ] A monthly-trend query renders a line chart.
- [ ] A single-scalar result (e.g. one total) renders a table with no chart and no error.
- [ ] `runs.chart_spec_json` is persisted and re-served identically on `GET /runs/{id}`.
