from __future__ import annotations

import json
from typing import Any

from .. import db, extraction, llm, repo
from ..text import split_chapters, split_scenes, tokenize


def create_book_from_text(title: str, author: str, text: str, genre: str = "网文") -> dict:
    chapters = split_chapters(text)
    if not chapters:
        raise ValueError("没有解析出章节，请检查文本格式")
    book = repo.create_book(title, author, genre)
    repo.insert_chapters(book["id"], chapters)
    return {"book": book, "chapters": len(chapters)}


def clear_knowledge(book_id: int) -> None:
    for table in ("chunks", "relations", "events", "threads", "states", "issues"):
        db.execute(f"DELETE FROM {table} WHERE book_id = ?", (book_id,))
    db.execute("DELETE FROM entities WHERE book_id = ?", (book_id,))


def load_ingest_input(book_id: int) -> dict:
    chapters = repo.list_chapters(book_id)
    entities = repo.list_entities(book_id)
    existing_names = [e["name"] for e in entities if e["type"] == "character"]
    existing_states: dict[str, dict] = {}
    for e in entities:
        if e["type"] != "character":
            continue
        st = repo.get_state_at(book_id, e["id"])
        if st:
            existing_states[e["name"]] = st
    return {
        "book_id": book_id,
        "chapters": [
            {"idx": c["idx"], "title": c["title"], "text": c["clean_text"]}
            for c in chapters
        ],
        "existing_names": existing_names,
        "existing_states": existing_states,
    }


def _entity_id(book_id: int, type_: str, name: str, chapter_idx: int, cache: dict) -> int:
    key = (type_, name)
    if key in cache:
        return cache[key]
    eid = repo.upsert_entity(book_id, type_, name, first_chapter=chapter_idx)
    cache[key] = eid
    return eid


def persist_extractions(book_id: int, extractions: list[dict]) -> dict:
    cache: dict[tuple[str, str], int] = {}
    stats = {
        "chapters": 0,
        "entities": 0,
        "relations": 0,
        "states": 0,
        "threads": 0,
        "events": 0,
        "chunks": 0,
    }
    extractions = sorted(extractions, key=lambda x: int(x.get("chapter_idx") or 0))

    for ex in extractions:
        chapter_idx = int(ex.get("chapter_idx") or 1)
        repo.update_chapter_summary(book_id, chapter_idx, ex.get("summary", ""))
        stats["chapters"] += 1

        # 1) 实体
        for e in ex.get("entities", []):
            eid = repo.upsert_entity(
                book_id,
                e.get("type", "character"),
                e.get("name", ""),
                description=e.get("description", ""),
                aliases=e.get("aliases", []),
                first_chapter=int(e.get("first_chapter") or chapter_idx),
                attributes=e.get("attributes") or {},
            )
            if eid:
                cache[(e.get("type", "character"), e.get("name", ""))] = eid
                stats["entities"] += 1

        # 2) 关系
        for r in ex.get("relations", []):
            src = _entity_id(book_id, "character", r.get("src", ""), chapter_idx, cache)
            dst = _entity_id(book_id, "character", r.get("dst", ""), chapter_idx, cache)
            if src and dst and src != dst:
                repo.insert_relation(
                    book_id, src, dst, r.get("type", "relation"),
                    since_chapter=chapter_idx, evidence_chapter=chapter_idx,
                )
                stats["relations"] += 1

        # 3) 状态（缺失字段继承上一章）
        for st in ex.get("states", []):
            eid = _entity_id(book_id, "character", st.get("name", ""), chapter_idx, cache)
            if not eid:
                continue
            prev = repo.get_state_at(book_id, eid, chapter_idx - 1) or {}
            repo.upsert_state(
                book_id, eid, chapter_idx,
                realm=st.get("realm") or prev.get("realm", ""),
                location=st.get("location") or prev.get("location", ""),
                alive=int(st.get("alive", 1)),
                note=st.get("note", ""),
            )
            stats["states"] += 1

        # 4) 伏笔
        for t in ex.get("threads", []):
            related_ids = []
            for name in t.get("related", []) or []:
                eid = cache.get(("character", name))
                if eid:
                    related_ids.append(eid)
            tid = repo.insert_thread(
                book_id,
                title=t.get("title", ""),
                setup_chapter=chapter_idx,
                type=t.get("type", "foreshadow"),
                status="open",
                planned_payoff=t.get("planned_payoff"),
                related=related_ids,
                note=t.get("note", ""),
            )
            if tid:
                stats["threads"] += 1

        # 5) 事件
        for ev in ex.get("events", []):
            db.execute(
                """INSERT INTO events(book_id, chapter_idx, type, participants, location, description, thread_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    book_id,
                    chapter_idx,
                    ev.get("type", "chapter"),
                    json.dumps(ev.get("participants", []), ensure_ascii=False),
                    ev.get("location", ""),
                    ev.get("description", ""),
                    ev.get("thread_id"),
                ),
            )
            stats["events"] += 1

        # 6) 场景 chunk + 向量
        scenes = ex.get("scenes") or split_scenes(ex.get("text", ""))
        if scenes:
            embeddings = llm.embed_texts(scenes)
            meta_entities = list(ex.get("characters", []))
            for i, (scene, emb) in enumerate(zip(scenes, embeddings)):
                toks = " ".join(tokenize(scene))
                repo.insert_chunk(
                    book_id,
                    chapter_idx,
                    i,
                    scene,
                    toks,
                    emb,
                    {
                        "title": ex.get("title", ""),
                        "entities": meta_entities,
                        "location": ex.get("location", ""),
                    },
                )
                stats["chunks"] += 1

    stats["entities"] = len(cache)
    return stats
