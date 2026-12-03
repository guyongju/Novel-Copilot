from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from .health_graph import run_health
from .ingest_graph import run_ingest
from .qa_graph import run_qa
from .state import SupervisorState


def _route(state: SupervisorState) -> str:
    task = (state.get("task") or "qa").lower()
    if task in {"qa", "health", "ingest", "prewrite"}:
        return task
    return "qa"


def _qa(state: SupervisorState):
    q = (state.get("payload") or {}).get("question", "")
    result = run_qa(int(state["book_id"]), q)
    return {"result": {"route": result.get("route"), "answer": result.get("answer"), "citations": result.get("citations")}}


def _health(state: SupervisorState):
    return {"result": run_health(int(state["book_id"]))}


def _ingest(state: SupervisorState):
    return {"result": run_ingest(int(state["book_id"]))}


def _prewrite(state: SupervisorState):
    return {
        "result": {
            "message": "预写需要人工确认，请调用 POST /api/books/{book_id}/prewrite",
            "book_id": state["book_id"],
        }
    }


def build_graph():
    g = StateGraph(SupervisorState)
    g.add_node("qa", _qa)
    g.add_node("health", _health)
    g.add_node("ingest", _ingest)
    g.add_node("prewrite", _prewrite)
    g.add_conditional_edges(
        START,
        _route,
        {"qa": "qa", "health": "health", "ingest": "ingest", "prewrite": "prewrite"},
    )
    for n in ("qa", "health", "ingest", "prewrite"):
        g.add_edge(n, END)
    return g.compile()


def run_agent(task: str, book_id: int, payload: dict | None = None) -> dict:
    graph = build_graph()
    result = graph.invoke({"task": task, "book_id": book_id, "payload": payload or {}})
    return result.get("result") or {}


# 兼容早期名字
build_supervisor_graph = build_graph
