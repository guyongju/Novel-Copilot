from __future__ import annotations

import json
from typing import Any

from . import db


def jdumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def jloads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------- books
def create_book(title: str, author: str = "", genre: str = "网文") -> dict:
    book_id = db.execute(
        "INSERT INTO books(title, author, genre) VALUES (?, ?, ?)",
        (title.strip() or "未命名", author.strip(), genre.strip() or "网文"),
    )
    return get_book(book_id) or {}


def get_book(book_id: int) -> dict | None:
    return db.query_one("SELECT * FROM books WHERE id = ?", (book_id,))


def list_books() -> list[dict]:
    return db.query("SELECT * FROM books ORDER BY id DESC")


def delete_book(book_id: int) -> None:
    for table in ("chapters", "entities", "relations", "states", "events", "threads",
                  "outlines", "chunks", "issues", "drafts", "qa_logs"):
        db.execute(f"DELETE FROM {table} WHERE book_id = ?", (book_id,))
    db.execute("DELETE FROM books WHERE id = ?", (book_id,))


# ---------------------------------------------------------------- chapters
def insert_chapters(book_id: int, chapters: list[dict]) -> int:
    rows = []
    for i, ch in enumerate(chapters, start=1):
        rows.append((
            book_id,
            int(ch.get("idx") or i),
            ch.get("title") or f"第{i}章",
            ch.get("text") or "",
            ch.get("clean_text") or ch.get("text") or "",
            0,
            len(ch.get("clean_text") or ch.get("text") or ""),
        ))
    db.execute_many(
        """INSERT OR REPLACE INTO chapters(book_id, idx, title, raw_text, clean_text, summary, word_count)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        rows,
    )
    return len(rows)


def list_chapters(book_id: int) -> list[dict]:
    return db.query(
        "SELECT * FROM chapters WHERE book_id = ? ORDER BY idx",
        (book_id,),
    )


def get_chapter(book_id: int, idx: int) -> dict | None:
    return db.query_one(
        "SELECT * FROM chapters WHERE book_id = ? AND idx = ?",
        (book_id, idx),
    )


def update_chapter_summary(book_id: int, idx: int, summary: str) -> None:
    db.execute(
        "UPDATE chapters SET summary = ? WHERE book_id = ? AND idx = ?",
        (summary, book_id, idx),
    )


def max_chapter_idx(book_id: int) -> int:
    row = db.query_one("SELECT MAX(idx) AS m FROM chapters WHERE book_id = ?", (book_id,))
    return int(row["m"] or 0) if row else 0


# ---------------------------------------------------------------- entities
def _merge_aliases(old: list, new: list) -> list:
    out = []
    for x in list(old) + list(new):
        if x and x not in out:
            out.append(x)
    return out


def upsert_entity(
    book_id: int,
    type: str,
    name: str,
    description: str = "",
    aliases: list[str] | None = None,
    first_chapter: int = 1,
    attributes: dict | None = None,
) -> int:
    name = (name or "").strip()
    if not name:
        return 0

    # 同名直接更新
    row = db.query_one(
        "SELECT * FROM entities WHERE book_id = ? AND type = ? AND name = ?",
        (book_id, type, name),
    )
    # 简单模糊归并：包含关系且长度差 <= 1
    if not row:
        for cand in list_entities(book_id, type):
            cname = cand["name"]
            if cname == name:
                row = cand
                break
            if (cname in name or name in cname) and abs(len(cname) - len(name)) <= 1:
                row = cand
                break

    if row:
        row = dict(row)
        aliases_old = jloads(row.get("aliases"), [])
        aliases_new = _merge_aliases(aliases_old, aliases or [])
        if name != row["name"] and name not in aliases_new:
            aliases_new.append(name)
        desc = row.get("description") or ""
        if description and (not desc or int(first_chapter) < int(row.get("first_chapter") or 1)):
            desc = description
        attrs = jloads(row.get("attributes"), {})
        attrs.update(attributes or {})
        db.execute(
            """UPDATE entities SET aliases = ?, description = ?, first_chapter = ?, attributes = ?
               WHERE id = ?""",
            (
                jdumps(aliases_new),
                desc,
                min(int(row.get("first_chapter") or 1), int(first_chapter)),
                jdumps(attrs),
                row["id"],
            ),
        )
        return int(row["id"])

    entity_id = db.execute(
        """INSERT INTO entities(book_id, type, name, aliases, description, first_chapter, attributes)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (book_id, type, name, jdumps(_merge_aliases([], aliases or [])), description,
         int(first_chapter), jdumps(attributes or {})),
    )
    return entity_id


def list_entities(book_id: int, type: str | None = None) -> list[dict]:
    if type:
        rows = db.query(
            "SELECT * FROM entities WHERE book_id = ? AND type = ? ORDER BY id",
            (book_id, type),
        )
    else:
        rows = db.query("SELECT * FROM entities WHERE book_id = ? ORDER BY type, id", (book_id,))
    for r in rows:
        r["aliases"] = jloads(r.get("aliases"), [])
        r["attributes"] = jloads(r.get("attributes"), {})
    return rows


def get_entity(book_id: int, entity_id: int) -> dict | None:
    row = db.query_one("SELECT * FROM entities WHERE book_id = ? AND id = ?", (book_id, entity_id))
    if row:
        row["aliases"] = jloads(row.get("aliases"), [])
        row["attributes"] = jloads(row.get("attributes"), {})
    return row


def get_entity_by_name(book_id: int, name: str) -> dict | None:
    name = (name or "").strip()
    if not name:
        return None
    row = db.query_one(
        "SELECT * FROM entities WHERE book_id = ? AND name = ?",
        (book_id, name),
    )
    if row:
        row["aliases"] = jloads(row.get("aliases"), [])
        row["attributes"] = jloads(row.get("attributes"), {})
        return row
    for ent in list_entities(book_id):
        if name == ent["name"] or name in ent.get("aliases", []):
            return ent
    return None


def find_mention_entities(book_id: int, text: str) -> list[dict]:
    """按名称长度降序匹配文本中提到的实体。"""
    text = text or ""
    hits = []
    for ent in list_entities(book_id):
        names = [ent["name"]] + list(ent.get("aliases") or [])
        for n in sorted(names, key=len, reverse=True):
            if n and n in text:
                hits.append(ent)
                break
    return hits


# ---------------------------------------------------------------- relations
def insert_relation(
    book_id: int,
    src_id: int,
    dst_id: int,
    type: str,
    since_chapter: int = 1,
    evidence_chapter: int = 1,
    confidence: float = 0.8,
) -> int:
    if not src_id or not dst_id or src_id == dst_id:
        return 0
    row = db.query_one(
        """SELECT id FROM relations WHERE book_id = ? AND src_id = ? AND dst_id = ? AND type = ?""",
        (book_id, src_id, dst_id, type),
    )
    if row:
        return int(row["id"])
    return db.execute(
        """INSERT INTO relations(book_id, src_id, dst_id, type, since_chapter, evidence_chapter, confidence)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (book_id, src_id, dst_id, type, since_chapter, evidence_chapter, confidence),
    )


def list_relations(book_id: int) -> list[dict]:
    return db.query(
        """SELECT r.*, s.name AS src_name, d.name AS dst_name
           FROM relations r
           JOIN entities s ON s.id = r.src_id
           JOIN entities d ON d.id = r.dst_id
           WHERE r.book_id = ? ORDER BY r.id""",
        (book_id,),
    )


def relations_of_entity(book_id: int, entity_id: int) -> list[dict]:
    return db.query(
        """SELECT r.*, s.name AS src_name, d.name AS dst_name
           FROM relations r
           JOIN entities s ON s.id = r.src_id
           JOIN entities d ON d.id = r.dst_id
           WHERE r.book_id = ? AND (r.src_id = ? OR r.dst_id = ?)""",
        (book_id, entity_id, entity_id),
    )


# ---------------------------------------------------------------- states
def upsert_state(
    book_id: int,
    entity_id: int,
    chapter_idx: int,
    realm: str = "",
    location: str = "",
    alive: int = 1,
    note: str = "",
) -> None:
    db.execute(
        """INSERT INTO states(book_id, entity_id, chapter_idx, realm, location, alive, note)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(entity_id, chapter_idx) DO UPDATE SET
             realm = excluded.realm,
             location = excluded.location,
             alive = excluded.alive,
             note = excluded.note""",
        (book_id, entity_id, int(chapter_idx), realm or "", location or "", 1 if alive else 0, note or ""),
    )


def get_state_at(book_id: int, entity_id: int, chapter_idx: int | None = None) -> dict | None:
    if chapter_idx is None:
        chapter_idx = 999999
    return db.query_one(
        """SELECT * FROM states
           WHERE book_id = ? AND entity_id = ? AND chapter_idx <= ?
           ORDER BY chapter_idx DESC LIMIT 1""",
        (book_id, entity_id, int(chapter_idx)),
    )


def list_states(book_id: int, entity_id: int) -> list[dict]:
    return db.query(
        "SELECT * FROM states WHERE book_id = ? AND entity_id = ? ORDER BY chapter_idx",
        (book_id, entity_id),
    )


def latest_states(book_id: int) -> list[dict]:
    rows = db.query(
        "SELECT * FROM states WHERE book_id = ? ORDER BY entity_id, chapter_idx DESC",
        (book_id,),
    )
    seen = set()
    out = []
    for r in rows:
        if r["entity_id"] in seen:
            continue
        seen.add(r["entity_id"])
        out.append(r)
    return out


# ---------------------------------------------------------------- threads
def insert_thread(
    book_id: int,
    title: str,
    setup_chapter: int,
    type: str = "foreshadow",
    status: str = "open",
    planned_payoff: int | None = None,
    related: list | None = None,
    note: str = "",
) -> int:
    title = (title or "").strip()
    if not title:
        return 0
    row = db.query_one(
        "SELECT id FROM threads WHERE book_id = ? AND title = ?",
        (book_id, title),
    )
    if row:
        return int(row["id"])
    return db.execute(
        """INSERT INTO threads(book_id, type, title, setup_chapter, status, planned_payoff, related, note)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (book_id, type, title, int(setup_chapter), status, planned_payoff, jdumps(related or []), note),
    )


def list_threads(book_id: int, status: str | None = None) -> list[dict]:
    if status:
        rows = db.query(
            "SELECT * FROM threads WHERE book_id = ? AND status = ? ORDER BY setup_chapter, id",
            (book_id, status),
        )
    else:
        rows = db.query("SELECT * FROM threads WHERE book_id = ? ORDER BY setup_chapter, id", (book_id,))
    for r in rows:
        r["related"] = jloads(r.get("related"), [])
    return rows


def open_threads(book_id: int) -> list[dict]:
    return list_threads(book_id, "open")


def update_thread(thread_id: int, **fields) -> None:
    allowed = {"status", "planned_payoff", "actual_payoff", "note", "type", "title"}
    parts, params = [], []
    for k, v in fields.items():
        if k in allowed:
            parts.append(f"{k} = ?")
            params.append(v)
    if not parts:
        return
    params.append(thread_id)
    db.execute(f"UPDATE threads SET {', '.join(parts)} WHERE id = ?", params)


# ---------------------------------------------------------------- outlines
def create_outline(
    book_id: int,
    chapter_idx: int,
    title: str = "",
    goal: str = "",
    conflict: str = "",
    turn: str = "",
    hook: str = "",
    level: str = "chapter",
    parent_id: int | None = None,
) -> int:
    return db.execute(
        """INSERT INTO outlines(book_id, level, parent_id, idx, title, goal, conflict, turn, hook)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (book_id, level, parent_id, chapter_idx, title, goal, conflict, turn, hook),
    )


def list_outline(book_id: int) -> list[dict]:
    return db.query("SELECT * FROM outlines WHERE book_id = ? ORDER BY idx, id", (book_id,))


def get_outline_for_chapter(book_id: int, chapter_idx: int) -> dict | None:
    return db.query_one(
        "SELECT * FROM outlines WHERE book_id = ? AND idx = ? ORDER BY id DESC LIMIT 1",
        (book_id, chapter_idx),
    )


# ---------------------------------------------------------------- chunks
def insert_chunk(
    book_id: int,
    chapter_idx: int,
    scene_idx: int,
    text: str,
    tokens: str,
    embedding: list[float],
    meta: dict,
) -> int:
    return db.execute(
        """INSERT INTO chunks(book_id, chapter_idx, scene_idx, text, tokens, embedding, meta)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (book_id, chapter_idx, scene_idx, text, tokens, jdumps(embedding), jdumps(meta)),
    )


def list_chunks(book_id: int, before_chapter: int | None = None) -> list[dict]:
    if before_chapter is None:
        rows = db.query("SELECT * FROM chunks WHERE book_id = ? ORDER BY chapter_idx, scene_idx", (book_id,))
    else:
        rows = db.query(
            "SELECT * FROM chunks WHERE book_id = ? AND chapter_idx <= ? ORDER BY chapter_idx, scene_idx",
            (book_id, before_chapter),
        )
    for r in rows:
        r["embedding"] = jloads(r.get("embedding"), [])
        r["meta"] = jloads(r.get("meta"), {})
    return rows


def count_chunks(book_id: int) -> int:
    row = db.query_one("SELECT COUNT(*) AS c FROM chunks WHERE book_id = ?", (book_id,))
    return int(row["c"] or 0) if row else 0


# ---------------------------------------------------------------- issues
def clear_issues(book_id: int) -> None:
    db.execute("DELETE FROM issues WHERE book_id = ?", (book_id,))


def insert_issue(
    book_id: int,
    type: str,
    description: str,
    severity: str = "P1",
    chapter_idx: int | None = None,
    evidence: str = "",
    suggestion: str = "",
) -> int:
    return db.execute(
        """INSERT INTO issues(book_id, chapter_idx, type, severity, description, evidence, suggestion)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (book_id, chapter_idx, type, severity, description, evidence, suggestion),
    )


def list_issues(book_id: int) -> list[dict]:
    return db.query(
        "SELECT * FROM issues WHERE book_id = ? ORDER BY severity, chapter_idx, id",
        (book_id,),
    )


# ---------------------------------------------------------------- drafts
def insert_draft(
    book_id: int,
    chapter_idx: int,
    brief: dict,
    content: str,
    model: str = "mock",
    score: float = 0.0,
    status: str = "draft",
) -> int:
    return db.execute(
        """INSERT INTO drafts(book_id, chapter_idx, brief, content, model, score, status)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (book_id, chapter_idx, jdumps(brief), content, model, float(score), status),
    )


def list_drafts(book_id: int) -> list[dict]:
    rows = db.query(
        "SELECT * FROM drafts WHERE book_id = ? ORDER BY id DESC",
        (book_id,),
    )
    for r in rows:
        r["brief"] = jloads(r.get("brief"), {})
    return rows


# ---------------------------------------------------------------- qa logs
def insert_qa_log(
    book_id: int,
    question: str,
    route: str,
    retrieved: list,
    answer: str,
    citations: list,
) -> int:
    return db.execute(
        """INSERT INTO qa_logs(book_id, question, route, retrieved, answer, citations)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (book_id, question, route, jdumps(retrieved), answer, jdumps(citations)),
    )


# ---------------------------------------------------------------- stats
def overview(book_id: int) -> dict:
    def count(table: str) -> int:
        row = db.query_one(f"SELECT COUNT(*) AS c FROM {table} WHERE book_id = ?", (book_id,))
        return int(row["c"] or 0) if row else 0

    return {
        "book": get_book(book_id),
        "chapters": count("chapters"),
        "entities": count("entities"),
        "relations": count("relations"),
        "threads": count("threads"),
        "open_threads": len(open_threads(book_id)),
        "chunks": count("chunks"),
        "issues": count("issues"),
        "drafts": count("drafts"),
        "characters": count_type(book_id, "character"),
    }


def count_type(book_id: int, type: str) -> int:
    row = db.query_one(
        "SELECT COUNT(*) AS c FROM entities WHERE book_id = ? AND type = ?",
        (book_id, type),
    )
    return int(row["c"] or 0) if row else 0
