# Capability: Uncertainty Handling & Deep-Dive Mode

_Phase 3. Wires the Phase-1 "clarification gate" and "deep-dive mode" stubs into real functionality._

## What It Does
Adds judgment to the loop: the agent pauses to ask a clarifying question only when a request is genuinely ambiguous OR about to run something expensive over large data; otherwise it proceeds on a best guess with clearly-flagged assumptions. An optional deep-dive mode runs several complementary analyses and synthesises a multi-angle summary.

## Inputs
| Input | Type | Source | Required |
|-------|------|--------|----------|
| question | string | `POST /ask` | yes |
| deep_dive | bool | `POST /ask` body | no (default false) |
| clarification answer | string | `POST /ask/clarify` (resume) | when paused |

## Outputs
| Output | Type | Destination |
|--------|------|-------------|
| clarification prompt | JSON (`{needs_clarification: true, question, why}`) | HTTP response (paused run) |
| flagged assumptions | string[] attached to the answer | `runs.assumptions_json` |
| deep-dive report | JSON (multiple sub-analyses + synthesis) | `runs.answer` + `runs.result_json` |

## External Calls
| System | Operation | On Failure |
|--------|-----------|------------|
| Gemini | classify ambiguity / cost-risk (folded into the plan call); deep-dive runs a bounded set of sub-queries | degrade to best-guess-with-assumptions rather than blocking |
| DuckDB | cost estimate (row count / scan size) to decide the "expensive" gate | if estimate fails, proceed with a flagged assumption |

## Business Rules
- The clarification gate fires only when (a) the plan is genuinely ambiguous, or (b) estimated scan exceeds `AGENT_EXPENSIVE_ROW_THRESHOLD` (default 5M). Otherwise best-guess-with-assumptions — never gratuitous questions.
- Paused runs are resumable via LangGraph interrupt + checkpoint; a resumed run continues from the plan node (human-in-the-loop pattern).
- Deep-dive is bounded (`AGENT_DEEPDIVE_MAX_ANGLES`, default 4) to keep cost predictable.
- When stuck, the agent shows what it tried (attempted SQL + errors) instead of failing silently.

## Success Criteria
- [ ] An ambiguous question ("show me the top ones") pauses with a specific clarifying question; answering it resumes and completes.
- [ ] An unambiguous question does NOT pause — it answers directly with any assumptions flagged.
- [ ] Deep-dive on a dataset returns ≥2 distinct sub-analyses plus a synthesis, within the angle cap.
- [ ] A query estimated above the expensive threshold prompts before running.
