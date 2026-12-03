from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


class IngestState(TypedDict, total=False):
    book_id: int
    chapters: list[dict]
    existing_names: list[str]
    existing_states: dict[str, dict]
    extractions: Annotated[list[dict], operator.add]
    stats: dict


class QAState(TypedDict, total=False):
    book_id: int
    question: str
    route: str
    entities: list[dict]
    chapter_hint: int | None
    retrieved: list[dict]
    answer: str
    citations: list[int]
    error: str


class HealthState(TypedDict, total=False):
    book_id: int
    issues: list[dict]
    persisted: list[dict]
    error: str


class PrewriteState(TypedDict, total=False):
    book_id: int
    chapter_idx: int
    intent: str
    constraints: dict
    brief: dict
    contexts: list[dict]
    facts: list[dict]
    threads: list[dict]
    drafts: Annotated[list[dict], operator.add]
    reviews: list[dict]
    issues: list[dict]
    best_draft: dict
    revised_draft: dict
    score: float
    revision_count: int
    approved: bool
    edited_content: str
    final_draft_id: int
    error: str


class SupervisorState(TypedDict, total=False):
    task: str
    book_id: int
    payload: dict[str, Any]
    result: dict[str, Any]
