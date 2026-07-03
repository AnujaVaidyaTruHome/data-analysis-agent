# Capability: Persistent Sessions & Follow-ups

_Phase 3. Wires the Phase-1 "cross-day persistence" and follow-up stubs into real functionality._

## What It Does
Groups asks into named, persistent sessions so the user can upload once and ask many questions, ask follow-ups that reference prior turns ("now break that down by month"), and return across days to a session with its full history intact.

## Inputs
| Input | Type | Source | Required |
|-------|------|--------|----------|
| session_id | string | `POST /ask`, `GET /sessions/{id}` | no (created on first ask if absent) |
| question | string | `POST /ask` | yes |

## Outputs
| Output | Type | Destination |
|--------|------|-------------|
| session | JSON (id, title, created_at, last_active_at) | `sessions` table + `GET /sessions` |
| turn history | JSON list of messages (user/assistant) + linked run_ids | `messages` table + `GET /sessions/{id}` |

## External Calls
| System | Operation | On Failure |
|--------|-----------|------------|
| Gemini | plan/SQL call now receives a compacted summary of the last N turns as context | on context-build failure, degrade to single-turn (still answers) |
| SQLite | persist `sessions` + `messages` rows | fatal for the turn; surface error |

## Business Rules
- Follow-up context is a **bounded** window (last `AGENT_HISTORY_TURNS`, default 6) of prior question→SQL→answer summaries — not raw result rows — to keep tokens (and cost) low.
- A follow-up that references a prior result ("that", "those") resolves against the most recent run in the session.
- Sessions persist in SQLite and survive restarts; reopening a session across days shows full history and the still-attached dataset(s).
- Session state lives in SQLite (the durable store), consistent with LangGraph in-run state; the graph reads the compacted history at plan time.

## Success Criteria
- [ ] Ask A, then a follow-up "break that down by month" answers using A's context (correct grouping without re-specifying the metric).
- [ ] Restarting the server and reopening the session shows all prior turns and keeps the dataset attached.
- [ ] Context sent to Gemini is capped to `AGENT_HISTORY_TURNS` turns (asserted on token count / prompt content).
