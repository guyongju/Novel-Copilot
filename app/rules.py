from __future__ import annotations

from collections import Counter

from . import repo
from .config import settings
from .extraction import BREAK_WORDS, DEATH_WORDS
from .text import realm_rank, sentences, truncate

APPEAR_WORDS = (
    "说道", "问道", "笑道", "冷笑", "冷哼", "沉声", "低声", "开口", "点头", "摇头",
    "走入", "走进", "走出", "出现", "站在", "坐在", "看着", "望向", "转身", "伸手",
    "缓步", "抬头", "低头", "皱眉", "沉默",
)


def _appears_in_note(note: str, name: str) -> bool:
    if not note:
        return False
    return any(w in note for w in APPEAR_WORDS)



def _has_breakthrough_for(chapter_text: str, name: str) -> bool:
    for s in sentences(chapter_text):
        if name in s and any(w in s for w in BREAK_WORDS):
            return True
    return False


def check_book(book_id: int) -> list[dict]:
    chapters = repo.list_chapters(book_id)
    if not chapters:
        return []
    chapter_map = {c["idx"]: c for c in chapters}
    max_ch = max(chapter_map) if chapter_map else 0
    entities = {e["id"]: e for e in repo.list_entities(book_id)}
    issues: list[dict] = []

    # 1) 已死亡角色再次出场
    for eid, ent in entities.items():
        if ent["type"] != "character":
            continue
        states = repo.list_states(book_id, eid)
        if len(states) < 2:
            continue
        dead = next((s for s in states if int(s.get("alive", 1)) == 0), None)
        if not dead:
            continue
        later = [
            s
            for s in states
            if s["chapter_idx"] > dead["chapter_idx"]
            and int(s.get("alive", 1)) == 1
            and _appears_in_note(s.get("note", ""), ent["name"])
        ]
        if later:
            first = later[0]
            issues.append(
                {
                    "type": "dead_reappear",
                    "severity": "P0",
                    "chapter_idx": first["chapter_idx"],
                    "description": f"角色「{ent['name']}」在第 {dead['chapter_idx']} 章已死亡，但在第 {first['chapter_idx']} 章再次出场。",
                    "evidence": truncate(first.get("note", ""), 160),
                    "suggestion": "确认是复活、替身、回忆还是设定冲突；若是误写，请修改出场章节或补写复活原因。",
                }
            )

    # 2) 境界倒退（同角色后一状态境界低于前一状态，且该章没有突破描述）
    for eid, ent in entities.items():
        if ent["type"] != "character":
            continue
        states = repo.list_states(book_id, eid)
        prev_rank = 0
        prev_state = None
        for st in states:
            r = realm_rank(st.get("realm", ""))
            if r == 0:
                continue
            if prev_rank and r < prev_rank and prev_state is not None:
                ch_text = (chapter_map.get(st["chapter_idx"]) or {}).get("clean_text", "")
                if not _has_breakthrough_for(ch_text, ent["name"]):
                    issues.append(
                        {
                            "type": "realm_regression",
                            "severity": "P1",
                            "chapter_idx": st["chapter_idx"],
                            "description": (
                                f"角色「{ent['name']}」的境界从「{prev_state.get('realm', '')}」"
                                f"倒退为「{st.get('realm', '')}」，且未发现突破/跌境说明。"
                            ),
                            "evidence": truncate(st.get("note", ""), 160),
                            "suggestion": "补写跌境原因（受伤/被废/秘法），或修正境界描述。",
                        }
                    )
            prev_rank = r
            prev_state = st

    # 3) 伏笔超期未回收（按书聚合，避免刷屏）
    overdue_threads = []
    for t in repo.open_threads(book_id):
        overdue = max_ch - int(t.get("setup_chapter") or 1)
        if overdue >= settings.thread_overdue_after:
            overdue_threads.append((t, overdue))
    if overdue_threads:
        max_overdue = max(x[1] for x in overdue_threads)
        names = "；".join(
            f"{truncate(t.get('title', ''), 24)}（第 {t.get('setup_chapter')} 章，{o} 章）"
            for t, o in overdue_threads[:6]
        )
        issues.append(
            {
                "type": "thread_overdue",
                "severity": "P1" if max_overdue >= settings.thread_overdue_after * 2 else "P2",
                "chapter_idx": min(int(t.get("setup_chapter") or 1) for t, _ in overdue_threads),
                "description": f"有 {len(overdue_threads)} 条伏笔超期未回收：{names}",
                "evidence": truncate(overdue_threads[0][0].get("note", "") or overdue_threads[0][0].get("title", ""), 160),
                "suggestion": "安排回收章节，或在伏笔账本中标记为“已放弃/长期线”。",
            }
        )

    # 4) 章节内高重复句子
    for ch in chapters:
        sents = [s.strip() for s in sentences(ch.get("clean_text", "")) if len(s.strip()) >= 12]
        if len(sents) < 4:
            continue
        counter = Counter(sents)
        dup = [(s, c) for s, c in counter.items() if c >= 2]
        ratio = sum(c for _, c in dup) / max(1, len(sents))
        if dup and (len(dup) >= 2 or ratio >= 0.25):
            sample = max(dup, key=lambda x: x[1])[0]
            issues.append(
                {
                    "type": "repetition",
                    "severity": "P2",
                    "chapter_idx": ch["idx"],
                    "description": f"第 {ch['idx']} 章存在明显重复句（{len(dup)} 组，重复占比 {ratio:.0%}）。",
                    "evidence": truncate(sample, 160),
                    "suggestion": "删改重复句，或合并相邻的同类描写。",
                }
            )

    # 5) 死亡词出现但未标记角色死亡（提示人工确认）
    for ch in chapters:
        text = ch.get("clean_text", "")
        if any(w in text for w in DEATH_WORDS):
            mentioned = [e["name"] for e in entities.values() if e["type"] == "character" and e["name"] in text]
            if mentioned:
                dead_states = []
                for name in mentioned:
                    ent = next((e for e in entities.values() if e["name"] == name), None)
                    if not ent:
                        continue
                    st = repo.get_state_at(book_id, ent["id"], ch["idx"])
                    if st and int(st.get("alive", 1)) == 0:
                        dead_states.append(name)
                if not dead_states:
                    issues.append(
                        {
                            "type": "death_unmarked",
                            "severity": "P2",
                            "chapter_idx": ch["idx"],
                            "description": f"第 {ch['idx']} 章出现死亡相关描述，但未识别到明确死亡角色。",
                            "evidence": truncate(text, 160),
                            "suggestion": "人工确认死亡角色，并在设定中更新生死状态。",
                        }
                    )

    # 去重 + 排序
    seen = set()
    uniq = []
    for i in issues:
        key = (i["type"], i.get("chapter_idx"), i["description"])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(i)
    uniq.sort(key=lambda x: ({"P0": 0, "P1": 1, "P2": 2}.get(x["severity"], 3), x.get("chapter_idx") or 0))
    return uniq


def persist_issues(book_id: int, issues: list[dict]) -> list[dict]:
    repo.clear_issues(book_id)
    for i in issues:
        repo.insert_issue(
            book_id,
            type=i["type"],
            description=i["description"],
            severity=i.get("severity", "P1"),
            chapter_idx=i.get("chapter_idx"),
            evidence=i.get("evidence", ""),
            suggestion=i.get("suggestion", ""),
        )
    return repo.list_issues(book_id)
