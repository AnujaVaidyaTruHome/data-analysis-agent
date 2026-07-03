"""Clarification gate node (Phase 3).

Placed AFTER ``plan_and_generate_sql``. It adds judgment to the loop: pause to
ask a clarifying question ONLY when a request is genuinely ambiguous OR about to
run something expensive over large data. Otherwise it proceeds on a best guess
with clearly-flagged assumptions — never gratuitous questions.

Decision order (cheap first):
  1. Heuristic: strong-ambiguity markers  -> pause.
  2. Heuristic: expensive scan (row estimate over threshold) -> pause.
  3. Heuristic: clearly specific question  -> proceed (optionally flag an
     assumption).
  4. Borderline: one minimal Gemini classification call (``clarify.md``).

Standard LangGraph node signature: ``clarify_gate(state) -> dict``.
"""

from __future__ import annotations

import json
import os
import re
import time
from functools import wraps

from graph.state import AgentState
from observability.events import get_logger

_log = get_logger("graph")

_DEFAULT_EXPENSIVE_ROW_THRESHOLD = 5_000_000


def _node(fn):
    @wraps(fn)
    def wrapper(state: AgentState) -> dict:
        start = time.perf_counter()
        run_id = state.get("run_id")
        try:
            result = fn(state) or {}
        except Exception as exc:  # noqa: BLE001 — fatal → route to handle_error
            _log.error("node.error", node=fn.__name__, run_id=run_id, error=str(exc))
            return {"error": str(exc)}
        _log.info(
            "node",
            node=fn.__name__,
            run_id=run_id,
            latency_ms=round((time.perf_counter() - start) * 1000, 1),
        )
        return result

    return wrapper


# Phrases that make a request genuinely under-specified (no metric / no subject).
_AMBIGUOUS_MARKERS = re.compile(
    r"\b(top ones?|the best ones?|the top|best ones?|"
    r"good ones?|which ones?|show me the top|the most|"
    r"interesting stuff|anything interesting|something useful)\b",
    re.IGNORECASE,
)

# Dangling references with no concrete noun attached.
_DANGLING_REF = re.compile(r"^\s*(show|give|get|find|list)\s+(me\s+)?(them|those|it)\s*\??\s*$",
                           re.IGNORECASE)


def _expensive_threshold() -> int:
    raw = os.getenv("AGENT_EXPENSIVE_ROW_THRESHOLD")
    try:
        return int(raw) if raw else _DEFAULT_EXPENSIVE_ROW_THRESHOLD
    except (TypeError, ValueError):
        return _DEFAULT_EXPENSIVE_ROW_THRESHOLD


def _estimated_rows(state: AgentState) -> int | None:
    """Cheap scan estimate from the profiled row count in the schema summary."""
    summary = state.get("schema_summary") or ""
    match = re.search(r"^Rows:\s*(\d+)", summary, re.MULTILINE)
    if match:
        try:
            return int(match.group(1))
        except ValueError:
            return None
    return None


def _heuristic_ambiguous(question: str) -> bool:
    q = (question or "").strip()
    if not q:
        return True
    if _DANGLING_REF.match(q):
        return True
    if _AMBIGUOUS_MARKERS.search(q):
        # "the top" is only ambiguous without a concrete metric/subject nearby.
        # Treat presence of the marker as ambiguous unless a clear quantity like
        # "top 5 products by revenue" is present.
        if re.search(r"top\s+\d+\s+\w+\s+by\s+\w+", q, re.IGNORECASE):
            return False
        return True
    # Extremely short, verb-less fragments ("revenue?", "top") lack an operation.
    words = re.findall(r"\w+", q)
    if len(words) <= 2:
        return True
    return False


def _llm_clarify(state: AgentState) -> dict | None:
    """Borderline case: one minimal Gemini call to classify ambiguity.

    Returns a ``needs_clarification`` payload if the model judges the request
    ambiguous, else ``None`` (proceed). Any failure degrades to proceeding.
    """
    from pathlib import Path

    from llm.client import LLMClient
    from graph.nodes import _extract_json

    prompt_path = Path(__file__).parent.parent / "prompts" / "clarify.md"
    system = prompt_path.read_text(encoding="utf-8").strip()
    user = (
        f"Question: {state.get('question', '')}\n\n"
        f"Planned SQL: {state.get('sql', '')}\n\n"
        f"Schema:\n{state.get('schema_summary', '')}\n\n"
        'Respond with ONLY JSON: '
        '{"ambiguous": true|false, "question": "...", "reason": "..."}'
    )
    try:
        raw = LLMClient().call_model(user, system=system)
        parsed = _extract_json(raw)
    except Exception:  # noqa: BLE001 — degrade to best-guess-with-assumptions
        return None
    if parsed.get("ambiguous"):
        return {
            "question": parsed.get("question") or "Could you clarify your request?",
            "reason": parsed.get("reason") or "The request is ambiguous.",
        }
    return None


@_node
def clarify_gate(state: AgentState) -> dict:
    """Decide: pause for clarification, or proceed with flagged assumptions."""
    # On a resume (the user already answered the clarifying question), never pause
    # again — the answer is folded into the question and must proceed to execute.
    if state.get("skip_clarify"):
        return {}

    question = state.get("question", "")

    # (1) Strong-ambiguity heuristic — pause without spending an LLM call.
    if _heuristic_ambiguous(question):
        payload = {
            "question": (
                "Your request is a bit open-ended. Which specific metric, column, "
                "or grouping should I focus on, and how many results do you want?"
            ),
            "reason": "The question is under-specified (no clear metric or subject).",
        }
        return {"needs_clarification": payload, "status": "paused"}

    # (2) Expensive-scan gate — pause before a very large scan.
    est_rows = _estimated_rows(state)
    threshold = _expensive_threshold()
    if est_rows is not None and est_rows > threshold:
        payload = {
            "question": (
                f"This will scan about {est_rows:,} rows, which may be slow/costly. "
                "Do you want me to proceed, or narrow the range first?"
            ),
            "reason": f"Estimated scan ({est_rows:,} rows) exceeds the "
            f"{threshold:,}-row expensive threshold.",
        }
        return {"needs_clarification": payload, "status": "paused"}

    # (3) Clear question — proceed. Flag a best-guess assumption when the plan
    # implies an interpretation the user did not state explicitly.
    assumptions = list(state.get("assumptions", []) or [])
    if re.search(r"\btop\b|\bbest\b|\brecent\b|\blatest\b", question, re.IGNORECASE) \
            and not re.search(r"\btop\s+\d+\b", question, re.IGNORECASE):
        assumptions.append(
            "Interpreted an unspecified result size as a sensible default "
            "(e.g. top 10); adjust if you meant a different count."
        )
    if assumptions:
        return {"assumptions": assumptions}
    return {}
