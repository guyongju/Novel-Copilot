from __future__ import annotations

import uuid

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, Send, interrupt

from .. import repo
from ..config import settings
from ..services import prewrite as prewrite_service
from .state import PrewriteState

_GRAPH = None


def _load(state: PrewriteState):
    book = repo.get_book(int(state["book_id"]))
    if not book:
        return {"error": "book not found"}
    return {
        "chapter_idx": int(state.get("chapter_idx") or (repo.max_chapter_idx(int(state["book_id"])) + 1)),
        "intent": state.get("intent") or "推进主线，制造新的冲突",
        "constraints": state.get("constraints") or {},
    }


def _plan(state: PrewriteState):
    brief = prewrite_service.build_brief(
        int(state["book_id"]),
        int(state["chapter_idx"]),
        state.get("intent", ""),
        state.get("constraints") or {},
    )
    return {"brief": brief}


def _retrieve(state: PrewriteState):
    contexts = prewrite_service.retrieve_context(
        int(state["book_id"]),
        int(state["chapter_idx"]),
        state.get("brief") or {},
    )
    return {"contexts": contexts}


def _fan_out(state: PrewriteState):
    return [
        Send(
            "draft",
            {
                "book_id": state["book_id"],
                "chapter_idx": state["chapter_idx"],
                "brief": state["brief"],
                "contexts": state.get("contexts") or [],
                "seed": i,
            },
        )
        for i in range(max(1, settings.max_drafts))
    ]


def _draft(payload: dict):
    draft = prewrite_service.generate_draft(
        payload.get("brief") or {},
        payload.get("contexts") or [],
        seed=int(payload.get("seed") or 0),
    )
    return {"drafts": [draft]}


def _select(state: PrewriteState):
    revised = state.get("revised_draft")
    candidates = [revised] if revised else (state.get("drafts") or [])
    if not candidates:
        return {"error": "no drafts", "score": 0, "issues": [], "reviews": []}
    reviews = [prewrite_service.review_draft(d, state.get("brief") or {}) for d in candidates]
    best_review = max(reviews, key=lambda r: r["score"])
    best = next((c for c in candidates if c.get("seed") == best_review.get("seed")), candidates[0])
    best = {**best, "score": best_review["score"]}
    issues = []
    for r in reviews:
        issues.extend(r.get("issues") or [])
    return {
        "best_draft": best,
        "score": best_review["score"],
        "reviews": reviews,
        "issues": issues,
    }


def _decide(state: PrewriteState) -> str:
    if state.get("error"):
        return "human"
    if float(state.get("score") or 0) >= settings.prewrite_threshold:
        return "human"
    if int(state.get("revision_count") or 0) >= 1:
        return "human"
    return "revise"


def _revise(state: PrewriteState):
    revised = prewrite_service.revise_draft(
        state.get("best_draft") or {},
        state.get("brief") or {},
        state.get("issues") or [],
        int(state.get("revision_count") or 0),
    )
    return {
        "revised_draft": revised,
        "revision_count": int(state.get("revision_count") or 0) + 1,
    }


def _human(state: PrewriteState):
    payload = {
        "brief": state.get("brief") or {},
        "drafts": state.get("drafts") or [],
        "best_draft": state.get("best_draft") or {},
        "issues": state.get("issues") or [],
        "score": state.get("score", 0),
        "note": "请确认是否采用这篇预写草稿；可传入 edited_content 覆盖正文。",
    }
    decision = interrupt(payload)
    if isinstance(decision, dict):
        return {
            "approved": bool(decision.get("approved", False)),
            "edited_content": decision.get("edited_content", "") or "",
        }
    return {"approved": bool(decision), "edited_content": ""}


def _finalize(state: PrewriteState):
    best = state.get("best_draft") or {}
    if not best:
        return {"final_draft_id": 0}
    draft_id = prewrite_service.finalize(
        int(state["book_id"]),
        int(state["chapter_idx"]),
        state.get("brief") or {},
        best,
        bool(state.get("approved", False)),
        state.get("edited_content", "") or "",
    )
    return {"final_draft_id": draft_id}


def build_prewrite_graph():
    g = StateGraph(PrewriteState)
    g.add_node("load", _load)
    g.add_node("plan", _plan)
    g.add_node("retrieve", _retrieve)
    g.add_node("draft", _draft)
    g.add_node("select", _select)
    g.add_node("revise", _revise)
    g.add_node("human", _human)
    g.add_node("finalize", _finalize)

    g.add_edge(START, "load")
    g.add_edge("load", "plan")
    g.add_edge("plan", "retrieve")
    g.add_conditional_edges("retrieve", _fan_out, ["draft"])
    g.add_edge("draft", "select")
    g.add_conditional_edges(
        "select",
        _decide,
        {"human": "human", "revise": "revise"},
    )
    g.add_edge("revise", "select")
    g.add_edge("human", "finalize")
    g.add_edge("finalize", END)
    return g


def get_prewrite_graph():
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_prewrite_graph().compile(checkpointer=MemorySaver())
    return _GRAPH


def start_prewrite(
    book_id: int,
    chapter_idx: int | None = None,
    intent: str = "",
    constraints: dict | None = None,
    thread_id: str | None = None,
) -> tuple[dict, str]:
    graph = get_prewrite_graph()
    thread_id = thread_id or f"prewrite:{book_id}:{chapter_idx or 0}:{uuid.uuid4().hex[:8]}"
    config = {"configurable": {"thread_id": thread_id}}
    result = graph.invoke(
        {
            "book_id": book_id,
            "chapter_idx": chapter_idx,
            "intent": intent,
            "constraints": constraints or {},
        },
        config=config,
    )
    return result, thread_id


def resume_prewrite(thread_id: str, approved: bool, edited_content: str = "") -> dict:
    graph = get_prewrite_graph()
    config = {"configurable": {"thread_id": thread_id}}
    return graph.invoke(
        Command(resume={"approved": approved, "edited_content": edited_content}),
        config=config,
    )
