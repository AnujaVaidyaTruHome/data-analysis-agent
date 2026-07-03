"""Conditional-edge routers for the data-analysis graph (see spec/agent.md)."""

from config.settings import get_settings
from graph.state import AgentState


def after_profile(state: AgentState) -> str:
    if state.get("error"):
        return "handle_error"
    return "plan_and_generate_sql"


def after_plan(state: AgentState) -> str:
    if state.get("error"):
        return "handle_error"
    return "execute_sql"


def after_execute(state: AgentState) -> str:
    if state.get("error"):
        return "handle_error"
    if state.get("last_sql_error"):
        max_attempts = get_settings().sql_max_attempts
        if state.get("attempts", 0) < max_attempts:
            return "retry_sql"
        return "handle_error"
    return "summarize_answer"


def after_summarize(state: AgentState) -> str:
    if state.get("error"):
        return "handle_error"
    return "finalize"
