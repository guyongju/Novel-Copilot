from __future__ import annotations

from langchain_core.tools import tool

from . import repo
from .retrieval import hybrid_search


@tool
def search_scenes(
    book_id: int,
    query: str,
    k: int = 6,
    before_chapter: int | None = None,
) -> list[dict]:
    """混合检索小说场景：关键词 + 向量 + 实体加权，返回带章节号的片段。"""
    return hybrid_search(book_id, query, k=k, before_chapter=before_chapter)


@tool
def get_entity_state(book_id: int, name: str, chapter_idx: int | None = None) -> dict:
    """查询某个角色截至第 N 章的状态（境界、位置、生死）。"""
    ent = repo.get_entity_by_name(book_id, name)
    if not ent:
        return {}
    st = repo.get_state_at(book_id, ent["id"], chapter_idx) or {}
    return {
        "name": ent["name"],
        "type": ent["type"],
        "realm": st.get("realm", ""),
        "location": st.get("location", ""),
        "alive": bool(st.get("alive", 1)),
        "chapter_idx": st.get("chapter_idx"),
    }


@tool
def list_open_threads(book_id: int) -> list[dict]:
    """列出尚未回收的伏笔。"""
    return repo.open_threads(book_id)
