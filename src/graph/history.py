"""Turn-history compaction (Phase 3).

Given a ``session_id``, load the prior turns (``messages`` joined to their
``runs``) and produce a compact, BOUNDED ``history_context`` string so a
follow-up like "now break that down by month" resolves against earlier turns.

Bounded by ``settings.history_turns`` (a *turn* = one user question + its
assistant answer). Answers are truncated to a short snippet and full result
sets are NEVER included, so the prompt stays small and cheap.
"""

from __future__ import annotations

from config.settings import get_settings

_ANSWER_SNIPPET_CHARS = 400


def _truncate(text: str, limit: int) -> str:
    text = (text or "").strip().replace("\n", " ")
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def build_history_context(session_id: str | None, limit: int | None = None) -> str:
    """Return a compact summary of the last ``limit`` turns of a session.

    Empty string when there is no session or no prior turns. The current
    (in-flight) turn is not yet persisted, so this only ever reflects history.
    """
    if not session_id:
        return ""

    if limit is None:
        limit = get_settings().history_turns

    from db.models import Message, RunRow
    from db.session import create_db_session

    with create_db_session() as session:
        messages = (
            session.query(Message)
            .filter(Message.session_id == session_id)
            .order_by(Message.created_at.asc(), Message.id.asc())
            .all()
        )
        if not messages:
            return ""

        # Group into (user question, assistant answer) turns in order.
        turns: list[dict] = []
        pending_q: str | None = None
        for msg in messages:
            if msg.role == "user":
                pending_q = msg.content
            elif msg.role == "assistant":
                answer = msg.content
                sql = None
                if msg.run_id:
                    run = session.get(RunRow, msg.run_id)
                    if run is not None:
                        sql = run.sql
                        answer = run.answer or answer
                turns.append(
                    {"question": pending_q or "", "answer": answer or "", "sql": sql}
                )
                pending_q = None

    if not turns:
        return ""

    recent = turns[-limit:]
    lines = ["Prior conversation (most recent last) — for follow-up context only:"]
    for idx, turn in enumerate(recent, start=1):
        lines.append(f"Turn {idx}:")
        lines.append(f"  Q: {_truncate(turn['question'], 300)}")
        lines.append(f"  A: {_truncate(turn['answer'], _ANSWER_SNIPPET_CHARS)}")
        if turn.get("sql"):
            lines.append(f"  SQL used: {_truncate(turn['sql'], 300)}")
    return "\n".join(lines)
