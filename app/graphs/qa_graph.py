from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from ..services import qa as qa_service
from ..tools import search_scenes
from .state import QAState


def _classify(state: QAState):
    q = state.get("question", "")
    return {
        "route": qa_service.classify_question(q),
        "entities": qa_service.link_entities(int(state["book_id"]), q),
        "chapter_hint": qa_service.chapter_hint(q),
    }


def _fact(state: QAState):
    return qa_service.fact_answer(
        int(state["book_id"]),
        state.get("entities") or [],
        state.get("chapter_hint"),
        state.get("question", ""),
    )


def _relation(state: QAState):
    return qa_service.relation_answer(
        int(state["book_id"]),
        state.get("entities") or [],
        state.get("chapter_hint"),
    )


def _aggregate(state: QAState):
    return qa_service.aggregate_answer(int(state["book_id"]), state.get("question", ""))


def _reasoning(state: QAState):
    hits = search_scenes.invoke(
        {
            "book_id": int(state["book_id"]),
            "query": state.get("question", ""),
            "k": 5,
            "before_chapter": state.get("chapter_hint"),
        }
    )
    return qa_service.reasoning_answer(
        int(state["book_id"]),
        state.get("question", ""),
        state.get("chapter_hint"),
        hits,
    )


def _verify(state: QAState):
    answer, citations = qa_service.verify_answer(
        state.get("answer", ""),
        state.get("citations") or [],
    )
    return {"answer": answer, "citations": citations}


def _save(state: QAState):
    qa_service.save_log(
        int(state["book_id"]),
        state.get("question", ""),
        state.get("route", ""),
        state.get("retrieved") or [],
        state.get("answer", ""),
        state.get("citations") or [],
    )
    return {}


def build_qa_graph():
    g = StateGraph(QAState)
    g.add_node("classify", _classify)
    g.add_node("fact", _fact)
    g.add_node("relation", _relation)
    g.add_node("aggregate", _aggregate)
    g.add_node("reasoning", _reasoning)
    g.add_node("verify", _verify)
    g.add_node("save", _save)

    g.add_edge(START, "classify")
    g.add_conditional_edges(
        "classify",
        lambda s: s.get("route") or "fact",
        {
            "fact": "fact",
            "relation": "relation",
            "aggregate": "aggregate",
            "reasoning": "reasoning",
        },
    )
    for n in ("fact", "relation", "aggregate", "reasoning"):
        g.add_edge(n, "verify")
    g.add_edge("verify", "save")
    g.add_edge("save", END)
    return g.compile()


def run_qa(book_id: int, question: str) -> dict:
    graph = build_qa_graph()
    return graph.invoke({"book_id": book_id, "question": question})
