from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from .. import rules
from .state import HealthState


def _scan(state: HealthState):
    return {"issues": rules.check_book(int(state["book_id"]))}


def _review(state: HealthState):
    # MVP：规则结果已足够；真实模式可在这里接 LLM 做语义复核。
    return {}


def _persist(state: HealthState):
    persisted = rules.persist_issues(int(state["book_id"]), state.get("issues") or [])
    return {"persisted": persisted}


def build_health_graph():
    g = StateGraph(HealthState)
    g.add_node("scan", _scan)
    g.add_node("review", _review)
    g.add_node("persist", _persist)
    g.add_edge(START, "scan")
    g.add_edge("scan", "review")
    g.add_edge("review", "persist")
    g.add_edge("persist", END)
    return g.compile()


def run_health(book_id: int) -> dict:
    graph = build_health_graph()
    result = graph.invoke({"book_id": book_id})
    return {
        "issues": result.get("issues") or [],
        "persisted": result.get("persisted") or [],
        "count": len(result.get("persisted") or []),
    }
