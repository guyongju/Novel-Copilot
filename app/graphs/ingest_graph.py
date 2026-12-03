from __future__ import annotations

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from .. import extraction
from ..services import ingest as ingest_service
from .state import IngestState


def _load(state: IngestState):
    return ingest_service.load_ingest_input(int(state["book_id"]))


def _fan_out(state: IngestState):
    chapters = state.get("chapters") or []
    return [
        Send(
            "extract",
            {
                "book_id": state["book_id"],
                "chapter": ch,
                "existing_names": state.get("existing_names") or [],
                "existing_states": state.get("existing_states") or {},
            },
        )
        for ch in chapters
    ]


def _extract(payload: dict):
    ch = payload["chapter"]
    ex = extraction.extract_chapter(
        payload["book_id"],
        int(ch["idx"]),
        ch.get("title", ""),
        ch.get("text", ""),
        payload.get("existing_names") or [],
        payload.get("existing_states") or {},
    )
    return {"extractions": [ex]}


def _persist(state: IngestState):
    stats = ingest_service.persist_extractions(int(state["book_id"]), state.get("extractions") or [])
    return {"stats": stats}


def build_ingest_graph():
    g = StateGraph(IngestState)
    g.add_node("load", _load)
    g.add_node("extract", _extract)
    g.add_node("persist", _persist)
    g.add_edge(START, "load")
    g.add_conditional_edges("load", _fan_out, ["extract"])
    g.add_edge("extract", "persist")
    g.add_edge("persist", END)
    return g.compile()


def run_ingest(book_id: int, clear: bool = True) -> dict:
    if clear:
        ingest_service.clear_knowledge(book_id)
    graph = build_ingest_graph()
    result = graph.invoke({"book_id": book_id}, config={"max_concurrency": 4})
    return result.get("stats") or {}
