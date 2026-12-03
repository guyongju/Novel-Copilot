from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class BookCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    author: str = ""
    genre: str = "网文"
    text: str = Field(..., min_length=1)


class QARequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)


class OutlineCreate(BaseModel):
    chapter_idx: int = Field(..., ge=1)
    title: str = ""
    goal: str = ""
    conflict: str = ""
    turn: str = ""
    hook: str = ""


class PrewriteRequest(BaseModel):
    chapter_idx: int | None = None
    intent: str = "推进主线，制造新的冲突"
    constraints: dict[str, Any] = Field(default_factory=dict)


class ResumeRequest(BaseModel):
    approved: bool = True
    edited_content: str = ""


class AgentRequest(BaseModel):
    task: str = "qa"
    book_id: int
    payload: dict[str, Any] = Field(default_factory=dict)
