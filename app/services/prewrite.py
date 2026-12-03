from __future__ import annotations

import random
import re
from collections import Counter

from .. import llm, repo
from ..retrieval import hybrid_search
from ..text import first_sentence, keywords, sentences, truncate


def _default_constraints() -> dict:
    return {"pov": "第三人称", "words": 900, "tone": "网文节奏，章末留钩子"}


def build_brief(book_id: int, chapter_idx: int, intent: str, constraints: dict | None = None) -> dict:
    constraints = {**_default_constraints(), **(constraints or {})}
    hint = str(constraints.get("outline_hint") or "").strip()
    if hint and (not intent or intent == "推进主线，制造新的冲突"):
        intent = hint.splitlines()[0][:120]
    chapters = repo.list_chapters(book_id)
    prev = [c for c in chapters if c["idx"] < chapter_idx][-3:]
    outline = repo.get_outline_for_chapter(book_id, chapter_idx)
    threads = repo.open_threads(book_id)
    characters = repo.list_entities(book_id, "character")[:6]

    facts = []
    for e in characters:
        st = repo.get_state_at(book_id, e["id"], chapter_idx - 1)
        if st:
            facts.append(
                {
                    "entity": e["name"],
                    "realm": st.get("realm", ""),
                    "location": st.get("location", ""),
                    "alive": bool(st.get("alive", 1)),
                    "source_chapter": st.get("chapter_idx"),
                }
            )

    if outline:
        beats = [
            {"idx": 1, "summary": outline.get("goal") or intent, "purpose": "目标"},
            {"idx": 2, "summary": outline.get("conflict") or "出现阻碍，主角目标受挫", "purpose": "冲突"},
            {"idx": 3, "summary": outline.get("turn") or "发现线索，局势反转", "purpose": "转折"},
            {"idx": 4, "summary": outline.get("hook") or "留下新问题，指向下一章", "purpose": "钩子"},
        ]
    elif hint:
        lines = [
            re.sub(r"^[\s\-*•\d.、]+", "", line).strip()
            for line in hint.splitlines()
            if line.strip()
        ]
        lines = [line for line in lines if line][:6]
        if len(lines) >= 2:
            beats = [
                {"idx": i + 1, "summary": line, "purpose": "大纲"}
                for i, line in enumerate(lines)
            ]
        else:
            beats = [
                {"idx": 1, "summary": intent, "purpose": "建立场景"},
                {"idx": 2, "summary": "一道冷厉的气息从侧面压来，来人拦住了去路。", "purpose": "制造张力"},
                {"idx": 3, "summary": "交手之间，对方招式里露出一个破绽，也露出一句不该说的话。", "purpose": "推进剧情"},
                {"idx": 4, "summary": "他带着这句没说完的话离开，暗处仍有人在看着他。", "purpose": "追读"},
            ]
    else:
        beats = [
            {"idx": 1, "summary": intent, "purpose": "建立场景"},
            {"idx": 2, "summary": "一道冷厉的气息从侧面压来，来人拦住了去路。", "purpose": "制造张力"},
            {"idx": 3, "summary": "交手之间，对方招式里露出一个破绽，也露出一句不该说的话。", "purpose": "推进剧情"},
            {"idx": 4, "summary": "他带着这句没说完的话离开，暗处仍有人在看着他。", "purpose": "追读"},
        ]

    risks = []
    for f in facts:
        if not f["alive"]:
            risks.append(f"{f['entity']} 已死亡，若本章出场需解释原因")
    for t in threads:
        overdue = chapter_idx - int(t.get("setup_chapter") or 1)
        if overdue >= 3:
            risks.append(f"伏笔「{truncate(t['title'], 30)}」已 {overdue} 章未回收，考虑本章推进")

    return {
        "chapter_idx": chapter_idx,
        "intent": intent,
        "pov": constraints.get("pov", "第三人称"),
        "word_target": int(constraints.get("words", 900)),
        "tone": constraints.get("tone", "网文节奏"),
        "beats": beats,
        "facts": facts,
        "threads": [
            {"id": t["id"], "title": t["title"], "action": "advance", "note": truncate(t["title"], 60)}
            for t in threads[:4]
        ],
        "risks": risks,
        "recent": [
            {"chapter_idx": c["idx"], "summary": truncate(c.get("summary", ""), 160)}
            for c in prev
        ],
        "outline_id": outline["id"] if outline else None,
    }


def retrieve_context(book_id: int, chapter_idx: int, brief: dict) -> list[dict]:
    names = [f["entity"] for f in brief.get("facts", [])]
    query = brief.get("intent", "") + " " + " ".join(names)
    hits = hybrid_search(
        book_id,
        query,
        k=6,
        before_chapter=chapter_idx,
        entity_names=names,
    )
    return hits


def _clean_beat(text: str) -> str:
    return re.sub(r"^(开场|冲突|转折|钩子)[：:]\s*", "", text or "").strip()


def _mock_draft(brief: dict, contexts: list[dict], seed: int) -> str:
    rng = random.Random(seed)
    facts = brief.get("facts") or []
    main = facts[0] if facts else {"entity": "主角", "realm": "", "location": "山门前"}
    name = main.get("entity", "主角")
    realm = main.get("realm", "")
    loc = main.get("location", "山门前") or "山门前"
    beats = brief.get("beats") or []
    intents = brief.get("intent", "推进主线")

    opening = [
        f"夜色压在{loc}上空，山风卷着湿冷的雾气，沿着石阶一层层漫上来。",
        f"{loc}的灯火被风吹得忽明忽暗，远处传来几声夜鸟的长鸣。",
        f"天边刚泛起一线灰白，{loc}已经有人醒来。",
    ][seed % 3]
    paras = [opening]

    if realm:
        paras.append(
            f"{name}站在石阶尽头，{realm}的灵力在经脉里缓缓流转。"
            f"他此行的目的只有一个：{intents}。"
        )
    else:
        paras.append(
            f"{name}站在石阶尽头，手指无意识地摩挲着袖口。"
            f"他此行的目的只有一个：{intents}。"
        )

    for i, beat in enumerate(beats):
        core = _clean_beat(beat.get("summary", "")).rstrip("。！？!?；;") + "。"
        if i == 0:
            paras.append("他没有急着动，先看清了四周的退路。")
        elif i == 1:
            paras.append(
                f"{core}空气骤然一紧，{name}脚下一顿，"
                f"灵力下意识地护住心脉。"
            )
            paras.append(f"“来得好快。”{name}低声说道，指尖已经按在剑柄上。")
        elif i == 2:
            paras.append(
                f"{core}{name}在混乱中捕捉到一线不对劲——对方的招式看似凶狠，"
                f"却总在关键处留了半寸。"
            )
        else:
            paras.append(
                f"{core}{name}没有再追，他低头看着掌心那道浅浅的血痕，"
                f"忽然意识到，真正麻烦的东西还在暗处。"
            )

    if contexts:
        style = first_sentence(contexts[0].get("text", ""))
        if style and style not in "".join(paras):
            paras.append(f"远处传来一声闷响，像是有什么东西正在醒来。{truncate(style, 60)}")

    paras.append(
        f"{name}收剑入鞘，转身往回走。风从背后推了他一把，"
        f"他没有回头，只是把脚步放得更稳了些。"
    )
    return "\n\n".join(p for p in paras if p.strip())


def generate_draft(brief: dict, contexts: list[dict], seed: int = 0) -> dict:
    if llm.available():
        ctx = "\n\n".join(
            f"[ch.{c['chapter_idx']}] {truncate(c['text'], 500)}" for c in contexts[:4]
        )
        prompt = (
            f"你是中文网文作者。根据下面的写作 brief 和原文参考，写一段约 "
            f"{brief.get('word_target', 900)} 字的新章草稿。\n"
            f"要求：{brief.get('pov', '第三人称')}；{brief.get('tone', '网文节奏')}；"
            f"只输出正文，不要解释，不要标题。\n\n"
            f"写作 brief：\n{brief}\n\n原文参考：\n{ctx}"
        )
        try:
            content = llm.chat(
                [{"role": "user", "content": prompt}],
                temperature=0.85,
            ).strip()
            if len(content) >= 300:
                return {
                    "seed": seed,
                    "content": content,
                    "model": llm.mode(),
                    "source": "llm",
                }
        except Exception:
            pass

    return {
        "seed": seed,
        "content": _mock_draft(brief, contexts, seed),
        "model": "mock",
        "source": "mock",
    }


def review_draft(draft: dict, brief: dict) -> dict:
    content = draft.get("content", "") or ""
    issues = []
    length = len(content)
    target = int(brief.get("word_target", 900))
    if length < max(300, target * 0.45):
        issues.append({"type": "too_short", "severity": "P2", "description": f"草稿仅 {length} 字，低于目标 {target} 字。"})
    if length > target * 2.2:
        issues.append({"type": "too_long", "severity": "P2", "description": f"草稿 {length} 字，明显超出目标。"})

    beats = brief.get("beats") or []
    covered = 0
    for b in beats:
        kws = keywords(b.get("summary", ""), top=4)
        if kws and any(k in content for k in kws):
            covered += 1
    coverage = covered / max(1, len(beats))
    if coverage < 0.75:
        issues.append(
            {
                "type": "beat_missing",
                "severity": "P1",
                "description": f"节拍覆盖不足（{covered}/{len(beats)}），可能有段落没落到 brief 上。",
            }
        )

    sents = [s.strip() for s in sentences(content) if len(s.strip()) >= 12]
    counter = Counter(sents)
    dup = [(s, c) for s, c in counter.items() if c >= 2]
    rep_ratio = sum(c for _, c in dup) / max(1, len(sents))
    if dup and rep_ratio >= 0.2:
        issues.append(
            {
                "type": "repetition",
                "severity": "P1",
                "description": f"重复句占比 {rep_ratio:.0%}，读起来会显得水。",
            }
        )

    # 硬风险：brief 里明确说已死亡的角色，草稿里却让其正常行动
    hard = 0
    for f in brief.get("facts") or []:
        if not f.get("alive") and f.get("entity") in content and "复活" not in content and "回忆" not in content:
            hard += 1
            issues.append(
                {
                    "type": "dead_character",
                    "severity": "P0",
                    "description": f"{f['entity']} 在 brief 中已死亡，草稿中却再次出场。",
                }
            )

    score = 50 + 30 * coverage + 10 * min(1.0, length / max(1, target)) - 20 * rep_ratio - 25 * hard
    score = max(0.0, min(100.0, score))
    return {
        "seed": draft.get("seed"),
        "score": round(score, 1),
        "issues": issues,
        "content": content,
        "model": draft.get("model", "mock"),
    }


def revise_draft(best: dict, brief: dict, issues: list[dict], revision_count: int) -> dict:
    content = best.get("content", "")
    if llm.available():
        prompt = (
            "下面是一段网文章节草稿和审稿意见。请做定向修改，保留原有情节，"
            "只改有问题的段落，输出完整正文，不要解释。\n\n"
            f"审稿意见：{issues}\n\n草稿：\n{content}"
        )
        try:
            new_content = llm.chat([{"role": "user", "content": prompt}], temperature=0.6).strip()
            if len(new_content) >= 300:
                return {"seed": -1, "content": new_content, "model": llm.mode(), "source": "llm"}
        except Exception:
            pass

    # mock 修订：补一个过渡段和章末钩子
    extra = (
        "\n\n他停下脚步，回头看了一眼来时的路。那一眼里，有他暂时说不清的东西。"
        "\n\n风更冷了。远处某个方向，似乎有一道目光，正隔着夜色落在他背上。"
    )
    return {
        "seed": -1,
        "content": content + extra,
        "model": "mock",
        "source": "mock",
    }


def finalize(book_id: int, chapter_idx: int, brief: dict, best: dict, approved: bool, edited: str = "") -> int:
    content = (edited or "").strip() or best.get("content", "")
    status = "approved" if approved else "rejected"
    return repo.insert_draft(
        book_id,
        chapter_idx,
        brief,
        content,
        model=best.get("model", "mock"),
        score=float(best.get("score", 0)),
        status=status,
    )
