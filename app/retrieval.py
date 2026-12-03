from __future__ import annotations

import math

from . import llm, repo
from .text import tokenize


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def _norm(values: list[float]) -> list[float]:
    if not values:
        return []
    lo, hi = min(values), max(values)
    if hi - lo < 1e-9:
        return [0.0 for _ in values]
    return [(v - lo) / (hi - lo) for v in values]


def hybrid_search(
    book_id: int,
    query: str,
    k: int = 8,
    before_chapter: int | None = None,
    entity_names: list[str] | None = None,
) -> list[dict]:
    chunks = repo.list_chunks(book_id, before_chapter)
    if not chunks:
        return []

    q_tokens = [t for t in tokenize(query) if len(t) >= 1]
    q_set = set(q_tokens)
    if not q_set:
        return []

    # 文档频率 / idf
    df: dict[str, int] = {}
    doc_tokens: list[set[str]] = []
    for c in chunks:
        toks = set((c.get("tokens") or "").split())
        if not toks:
            toks = set(tokenize(c.get("text", "")))
        doc_tokens.append(toks)
        for t in q_set & toks:
            df[t] = df.get(t, 0) + 1
    n = len(chunks)
    idf = {t: math.log((n + 1) / (df.get(t, 0) + 1)) + 1.0 for t in q_set}

    q_vec = llm.embed_text(query)
    entities = [e for e in (entity_names or []) if e]

    kw_scores: list[float] = []
    vec_scores: list[float] = []
    boosts: list[float] = []
    for c, toks in zip(chunks, doc_tokens):
        overlap = q_set & toks
        kw = sum(idf.get(t, 1.0) for t in overlap) / math.sqrt(len(toks) + 1)
        kw_scores.append(kw)
        vec_scores.append(_cosine(q_vec, c.get("embedding") or []))
        boost = 0.0
        text = c.get("text", "")
        if any(e in text for e in entities):
            boost += 1.0
        meta = c.get("meta") or {}
        if any(e in (meta.get("entities") or []) for e in entities):
            boost += 0.5
        if before_chapter:
            boost += 0.2 * (c.get("chapter_idx", 0) / max(1, before_chapter))
        boosts.append(boost)

    kw_n = _norm(kw_scores)
    vec_n = _norm(vec_scores)
    boost_n = _norm(boosts)

    ranked = []
    for i, c in enumerate(chunks):
        score = 0.55 * kw_n[i] + 0.35 * vec_n[i] + 0.10 * boost_n[i]
        ranked.append((score, i, c))
    ranked.sort(key=lambda x: x[0], reverse=True)
    top = ranked[: max(k * 3, 20)]

    docs = [c.get("text", "") for _, _, c in top]
    rerank = llm.rerank_scores(query, docs)
    rerank_n = _norm(rerank)
    final = []
    for j, (base, _, c) in enumerate(top):
        score = 0.55 * base + 0.45 * (rerank_n[j] if j < len(rerank_n) else 0.0)
        final.append(
            {
                "chunk_id": c.get("id"),
                "chapter_idx": c.get("chapter_idx"),
                "scene_idx": c.get("scene_idx"),
                "text": c.get("text", ""),
                "score": round(float(score), 4),
                "meta": c.get("meta") or {},
            }
        )
    final.sort(key=lambda x: x["score"], reverse=True)
    return final[:k]


def facts_for_entities(book_id: int, entity_ids: list[int], chapter_idx: int | None = None) -> list[dict]:
    facts = []
    for eid in entity_ids:
        ent = repo.get_entity(book_id, eid)
        if not ent:
            continue
        st = repo.get_state_at(book_id, eid, chapter_idx)
        facts.append(
            {
                "entity": ent["name"],
                "type": ent["type"],
                "description": ent.get("description", ""),
                "realm": (st or {}).get("realm", ""),
                "location": (st or {}).get("location", ""),
                "alive": bool((st or {}).get("alive", 1)),
                "state_chapter": (st or {}).get("chapter_idx"),
                "aliases": ent.get("aliases", []),
            }
        )
    return facts
