from __future__ import annotations

import re

from .. import llm, repo
from ..retrieval import hybrid_search
from ..text import first_sentence, truncate


def classify_question(question: str) -> str:
    q = question or ""
    if any(k in q for k in ("关系", "师父", "师傅", "弟子", "师兄", "师妹", "师姐", "师弟", "仇人", "父亲", "母亲", "未婚")):
        return "relation"
    if "介绍" in q and any(k in q for k in ("这本书", "本书", "小说", "故事", "背景")):
        return "aggregate"
    if any(
        k in q
        for k in (
            "哪些", "多少", "列出", "所有", "几个", "统计",
            "角色", "人物", "宗门", "势力", "门派", "家族",
            "功法", "技能", "神通", "剑法", "物品", "法宝",
            "设定", "世界观", "概括", "讲什么", "主要讲",
            "剧情", "故事", "背景",
        )
    ):
        return "aggregate"
    if any(k in q for k in ("为什么", "原因", "动机", "为何", "怎么想")):
        return "reasoning"
    return "fact"


def chapter_hint(question: str) -> int | None:
    m = re.search(r"第\s*(\d+)\s*章", question or "")
    return int(m.group(1)) if m else None


def link_entities(book_id: int, question: str) -> list[dict]:
    return repo.find_mention_entities(book_id, question)


def _cite(chapter: int | None) -> str:
    return f"[ch.{chapter}]" if chapter else ""


def fact_answer(book_id: int, entities: list[dict], chapter: int | None, question: str) -> dict:
    if not entities:
        # 没有链接到实体时不要直接拒答，先退回检索，避免“书中角色/这本书讲什么”被误判
        return reasoning_answer(book_id, question, chapter)
    ent = entities[0]
    if any(k in question for k in ("是谁", "是什么人", "介绍一下", "介绍下")):
        desc = ent.get("description") or "资料中没有更多描述。"
        return {
            "answer": f"{ent['name']}：{truncate(desc, 180)} {_cite(ent.get('first_chapter'))}",
            "citations": [ent.get("first_chapter")] if ent.get("first_chapter") else [],
            "retrieved": [],
        }
    # “什么时候死的”这类问题查死亡状态
    if any(k in question for k in ("死", "陨落", "身亡", "被杀", "战死")):
        states = repo.list_states(book_id, ent["id"])
        dead = next((s for s in states if int(s.get("alive", 1)) == 0), None)
        if dead:
            return {
                "answer": f"{ent['name']} 在第 {dead['chapter_idx']} 章死亡/陨落。{_cite(dead['chapter_idx'])}",
                "citations": [dead["chapter_idx"]],
                "retrieved": [],
            }

    st = repo.get_state_at(book_id, ent["id"], chapter)
    if st:
        status = "存活" if int(st.get("alive", 1)) else "已死亡"
        parts = [f"截至第 {st['chapter_idx']} 章，{ent['name']}"]
        if st.get("realm"):
            parts.append(f"境界为{st['realm']}")
        if st.get("location"):
            parts.append(f"所在地为{st['location']}")
        parts.append(f"状态为{status}")
        answer = "，".join(parts) + f"。{_cite(st['chapter_idx'])}"
        return {"answer": answer, "citations": [st["chapter_idx"]], "retrieved": []}

    # 非人物或没有状态，退回描述/检索
    desc = ent.get("description") or ""
    if desc:
        return {
            "answer": f"{ent['name']}：{truncate(desc, 180)} {_cite(ent.get('first_chapter'))}",
            "citations": [ent.get("first_chapter")] if ent.get("first_chapter") else [],
            "retrieved": [],
        }
    hits = hybrid_search(book_id, question, k=3, before_chapter=chapter)
    return reasoning_answer(book_id, question, chapter, hits)


def relation_answer(book_id: int, entities: list[dict], chapter: int | None) -> dict:
    if not entities:
        return {"answer": "资料中未找到相关人物。", "citations": [], "retrieved": []}
    names = {e["name"]: e for e in entities}
    rows = []
    for ent in entities:
        rows.extend(repo.relations_of_entity(book_id, ent["id"]))
    # 去重
    seen = set()
    uniq = []
    for r in rows:
        key = (r["src_id"], r["dst_id"], r["type"])
        if key not in seen:
            seen.add(key)
            uniq.append(r)

    if len(entities) >= 2:
        a, b = entities[0], entities[1]
        direct = [
            r for r in uniq
            if {r["src_id"], r["dst_id"]} == {a["id"], b["id"]}
        ]
        if direct:
            parts = []
            cits = []
            for r in direct:
                parts.append(f"{r['src_name']}是{r['dst_name']}的{r['type']}")
                cits.append(r.get("evidence_chapter") or 1)
            return {
                "answer": "；".join(parts) + "。" + "".join(_cite(c) for c in cits[:1]),
                "citations": cits[:1],
                "retrieved": [],
            }

    if not uniq:
        return {"answer": "资料中未找到明确的人物关系。", "citations": [], "retrieved": []}

    lines = []
    cits = []
    for r in uniq[:8]:
        lines.append(f"{r['src_name']}是{r['dst_name']}的{r['type']}")
        cits.append(r.get("evidence_chapter") or 1)
    return {
        "answer": "；".join(lines) + "。" + "".join(_cite(c) for c in cits[:1]),
        "citations": cits[:1],
        "retrieved": [],
    }


def aggregate_answer(book_id: int, question: str) -> dict:
    q = question or ""
    if any(k in q for k in ("伏笔", "线索", "没回收", "未回收")):
        threads = repo.open_threads(book_id)
        if not threads:
            return {"answer": "当前没有未回收的伏笔。", "citations": [], "retrieved": []}
        lines = [
            f"- {truncate(t['title'], 50)}（第 {t['setup_chapter']} 章埋设）[ch.{t['setup_chapter']}]"
            for t in threads
        ]
        cits = [t["setup_chapter"] for t in threads]
        return {
            "answer": f"当前有 {len(threads)} 条未回收伏笔：\n" + "\n".join(lines),
            "citations": cits,
            "retrieved": [],
        }

    if any(k in q for k in ("死", "死亡", "陨落")):
        dead = []
        for e in repo.list_entities(book_id, "character"):
            st = repo.get_state_at(book_id, e["id"])
            if st and int(st.get("alive", 1)) == 0:
                dead.append((e["name"], st["chapter_idx"]))
        if not dead:
            return {"answer": "当前没有识别到已死亡角色。", "citations": [], "retrieved": []}
        lines = [f"- {n}（第 {c} 章）[ch.{c}]" for n, c in dead]
        return {
            "answer": f"已死亡角色 {len(dead)} 人：\n" + "\n".join(lines),
            "citations": [c for _, c in dead],
            "retrieved": [],
        }

    if any(k in q for k in ("宗门", "势力", "门派", "家族")):
        factions = repo.list_entities(book_id, "faction")
        if not factions:
            return {"answer": "当前没有识别到宗门/势力。", "citations": [], "retrieved": []}
        lines = [
            f"- {e['name']}：{truncate(e.get('description', ''), 50)} [ch.{e.get('first_chapter') or 1}]"
            for e in factions
        ]
        return {
            "answer": f"共识别到 {len(factions)} 个宗门/势力：\n" + "\n".join(lines),
            "citations": [e.get("first_chapter") or 1 for e in factions],
            "retrieved": [],
        }

    if any(k in q for k in ("功法", "技能", "神通", "剑法", "刀法")):
        skills = repo.list_entities(book_id, "skill")
        if not skills:
            return {"answer": "当前没有识别到功法/技能。", "citations": [], "retrieved": []}
        lines = [
            f"- {e['name']}：{truncate(e.get('description', ''), 50)} [ch.{e.get('first_chapter') or 1}]"
            for e in skills
        ]
        return {
            "answer": f"共识别到 {len(skills)} 个功法/技能：\n" + "\n".join(lines),
            "citations": [e.get("first_chapter") or 1 for e in skills],
            "retrieved": [],
        }

    if any(k in q for k in ("物品", "法宝", "道具", "令牌")):
        items = repo.list_entities(book_id, "item")
        if not items:
            return {"answer": "当前没有识别到重要物品。", "citations": [], "retrieved": []}
        lines = [
            f"- {e['name']}：{truncate(e.get('description', ''), 50)} [ch.{e.get('first_chapter') or 1}]"
            for e in items
        ]
        return {
            "answer": f"共识别到 {len(items)} 个重要物品：\n" + "\n".join(lines),
            "citations": [e.get("first_chapter") or 1 for e in items],
            "retrieved": [],
        }

    if any(k in q for k in ("人物", "角色", "谁")):
        chars = repo.list_entities(book_id, "character")
        lines = [f"- {e['name']}：{truncate(e.get('description', ''), 40)} [ch.{e.get('first_chapter') or 1}]" for e in chars]
        return {
            "answer": f"共识别到 {len(chars)} 个角色：\n" + "\n".join(lines),
            "citations": [e.get("first_chapter") or 1 for e in chars],
            "retrieved": [],
        }

    # 介绍 / 概括 / 世界观 / 设定 / 剧情
    book = repo.get_book(book_id) or {}
    chars = repo.list_entities(book_id, "character")
    factions = repo.list_entities(book_id, "faction")
    threads = repo.open_threads(book_id)
    chapters = repo.list_chapters(book_id)
    last_summary = truncate((chapters[-1].get("summary", "") if chapters else ""), 180)
    names = "、".join(e["name"] for e in chars[:6]) or "暂未识别"
    faction_names = "、".join(e["name"] for e in factions[:6]) or "暂未识别"
    answer = (
        f"《{book.get('title', '本书')}》共 {len(chapters)} 章。"
        f"主要角色：{names}；主要势力：{faction_names}；"
        f"当前未回收伏笔 {len(threads)} 条。"
    )
    if last_summary:
        answer += f"\n最近一章：{last_summary}"
    cits = [chapters[-1]["idx"]] if chapters else []
    return {"answer": answer, "citations": cits, "retrieved": []}


def reasoning_answer(
    book_id: int,
    question: str,
    chapter: int | None,
    hits: list[dict] | None = None,
) -> dict:
    hits = hits if hits is not None else hybrid_search(book_id, question, k=5, before_chapter=chapter)
    if not hits:
        return {"answer": "资料中未找到足够信息回答这个问题。", "citations": [], "retrieved": []}

    answer = llm.answer_with_context(question, hits)
    if not answer:
        chunks = []
        for h in hits[:3]:
            s = first_sentence(h["text"])
            if s:
                chunks.append(f"{truncate(s, 120)} [ch.{h['chapter_idx']}]")
        answer = "根据原文：" + "；".join(chunks) if chunks else "资料中未找到足够信息。"

    return {
        "answer": answer,
        "citations": [h["chapter_idx"] for h in hits[:3]],
        "retrieved": [
            {"chapter_idx": h["chapter_idx"], "text": truncate(h["text"], 180), "score": h["score"]}
            for h in hits
        ],
    }


def verify_answer(answer: str, valid_chapters: list[int]) -> tuple[str, list[int]]:
    valid = {int(c) for c in valid_chapters if c}
    used = [int(x) for x in re.findall(r"\[ch\.(\d+)\]", answer or "")]

    def repl(m):
        c = int(m.group(1))
        return m.group(0) if c in valid else ""

    cleaned = re.sub(r"\[ch\.(\d+)\]", repl, answer or "")
    cleaned = re.sub(r"[ \t]+", " ", cleaned).strip()
    citations = [c for c in used if c in valid]
    if not cleaned:
        cleaned = "资料不足，无法确定。"
        citations = []
    return cleaned, citations


def save_log(book_id: int, question: str, route: str, retrieved: list, answer: str, citations: list) -> None:
    repo.insert_qa_log(book_id, question, route, retrieved, answer, citations)
