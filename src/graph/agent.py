from langgraph.graph import StateGraph, END

from graph.state import AgentState
from graph.nodes import (
    profile_dataset,
    plan_and_generate_sql,
    execute_sql,
    retry_sql,
    summarize_answer,
    finalize,
    handle_error,
)
from graph.mask_pii import mask_pii
from graph.clarify import clarify_gate
from graph.deep_dive import deep_dive
from graph.edges import (
    after_profile,
    after_mask,
    after_plan,
    after_clarify,
    after_execute,
    after_summarize,
)
from graph.checkpoint import get_checkpointer


def _build_graph():
    g = StateGraph(AgentState)
    g.add_node("profile_dataset", profile_dataset)
    g.add_node("mask_pii", mask_pii)
    g.add_node("plan_and_generate_sql", plan_and_generate_sql)
    g.add_node("clarify_gate", clarify_gate)
    g.add_node("execute_sql", execute_sql)
    g.add_node("retry_sql", retry_sql)
    g.add_node("summarize_answer", summarize_answer)
    g.add_node("deep_dive", deep_dive)
    g.add_node("finalize", finalize)
    g.add_node("handle_error", handle_error)

    g.set_entry_point("profile_dataset")
    g.add_conditional_edges(
        "profile_dataset",
        after_profile,
        {"mask_pii": "mask_pii", "handle_error": "handle_error"},
    )
    g.add_conditional_edges(
        "mask_pii",
        after_mask,
        {"plan_and_generate_sql": "plan_and_generate_sql", "handle_error": "handle_error"},
    )
    g.add_conditional_edges(
        "plan_and_generate_sql",
        after_plan,
        {"clarify_gate": "clarify_gate", "handle_error": "handle_error"},
    )
    g.add_conditional_edges(
        "clarify_gate",
        after_clarify,
        {"execute_sql": "execute_sql", "end": END, "handle_error": "handle_error"},
    )
    g.add_conditional_edges(
        "execute_sql",
        after_execute,
        {
            "summarize_answer": "summarize_answer",
            "retry_sql": "retry_sql",
            "handle_error": "handle_error",
        },
    )
    g.add_edge("retry_sql", "execute_sql")
    g.add_conditional_edges(
        "summarize_answer",
        after_summarize,
        {"finalize": "finalize", "deep_dive": "deep_dive", "handle_error": "handle_error"},
    )
    g.add_edge("deep_dive", "finalize")
    g.add_edge("finalize", END)
    g.add_edge("handle_error", END)
    # Compiled WITH the SqliteSaver so per-run state survives a process restart.
    return g.compile(checkpointer=get_checkpointer())


agentic_ai = _build_graph()
