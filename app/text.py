from __future__ import annotations

import re
from collections import Counter

try:
    import jieba

    jieba.setLogLevel(20)
except Exception:  # pragma: no cover
    jieba = None


CHAPTER_RE = re.compile(
    r"(?m)^\s*(第[0-9零一二三四五六七八九十百千万两]+章[^\n]{0,40})\s*$"
)

AD_PATTERNS = [
    r"本章未完[，,].{0,30}",
    r"请收藏本站.{0,30}",
    r"手机版阅读网址[:：]?\s*\S*",
    r"加入书签.{0,20}",
    r"投推荐票.{0,20}",
    r"（本章完）",
    r"\(本章完\)",
    r"www\.[A-Za-z0-9.\-]+",
    r"https?://\S+",
    r"作者的话[:：].{0,80}",
    r"PS[:：].{0,80}",
]

STOPWORDS = set(
    """的 了 在 是 我 你 他 她 它 我们 你们 他们 这 那 这个 那个 这些 那些
    一个 一些 什么 怎么 为什么 因为 所以 但是 然后 如果 虽然 可是 而且
    已经 还是 就是 只是 不是 没有 可以 自己 现在 时候 地方 东西 事情 问题
    心中 身上 手中 眼中 嘴角 脸上 头上 脚下 一边 一下 一样 这种 那种
    说道 问道 笑道 冷声 低声 大声 看着 望向 转身 伸手 点头 摇头 皱眉
    起来 出来 过来 过去 下来 上去 回来 回去 知道 觉得 认为 看到 听到
    长老 宗主 弟子 师兄 师妹 师姐 师弟 师父 师傅 前辈 大人 公子 姑娘
    """.split()
)

REALM_WORDS = ["炼气", "筑基", "金丹", "元婴", "化神", "炼虚", "合体", "大乘", "渡劫"]
REALM_RANK = {w: i + 1 for i, w in enumerate(REALM_WORDS)}

REALM_RE = re.compile(
    r"(炼气|筑基|金丹|元婴|化神|炼虚|合体|大乘|渡劫)(?:期|初期|中期|后期|圆满|大圆满)?"
)


def clean_text(text: str) -> str:
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\ufeff", "")
    text = text.replace("\u3000", " ")
    for pat in AD_PATTERNS:
        text = re.sub(pat, "", text, flags=re.IGNORECASE)
    lines = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            lines.append("")
            continue
        # 纯符号/分隔线
        if re.fullmatch(r"[-=_*~—\s]{3,}", line):
            continue
        lines.append(line)
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _split_long_block(block: str, limit: int = 2200) -> list[str]:
    if len(block) <= limit:
        return [block]
    sents = sentences(block)
    out, cur = [], ""
    for s in sents:
        if len(cur) + len(s) > limit and cur:
            out.append(cur.strip())
            cur = s
        else:
            cur += s
    if cur.strip():
        out.append(cur.strip())
    return out


def split_chapters(text: str) -> list[dict]:
    text = clean_text(text)
    if not text:
        return []
    matches = list(CHAPTER_RE.finditer(text))
    chapters: list[dict] = []
    if len(matches) >= 2:
        pre = text[: matches[0].start()].strip()
        if pre:
            chapters.append({"title": "序章", "text": pre})
        for i, m in enumerate(matches):
            start = m.end()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
            body = text[start:end].strip()
            title = m.group(1).strip()
            if body:
                chapters.append({"title": title, "text": body})
        if not chapters:
            chapters = [{"title": "第1章", "text": text}]
    else:
        blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
        if not blocks:
            blocks = [text]
        cur = ""
        for b in blocks:
            if len(cur) + len(b) > 2600 and cur:
                chapters.append({"title": f"第{len(chapters) + 1}章", "text": cur.strip()})
                cur = b
            else:
                cur += ("\n\n" if cur else "") + b
        if cur.strip():
            chapters.append({"title": f"第{len(chapters) + 1}章", "text": cur.strip()})
        # 单块太大时再切
        expanded: list[dict] = []
        for ch in chapters:
            for part in _split_long_block(ch["text"], 3000):
                expanded.append({"title": ch["title"] if len(expanded) == 0 else f"第{len(expanded) + 1}章", "text": part})
        chapters = expanded

    out = []
    for i, ch in enumerate(chapters, start=1):
        body = clean_text(ch["text"])
        out.append(
            {
                "idx": i,
                "title": ch["title"] or f"第{i}章",
                "text": body,
                "clean_text": body,
            }
        )
    return out


def sentences(text: str) -> list[str]:
    if not text:
        return []
    parts = re.split(r"(?<=[。！？!?；;])", text)
    return [p.strip() for p in parts if p and p.strip()]


def split_scenes(text: str, target: int = 600, max_len: int = 1000) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n+", text) if p.strip()]
    scenes: list[str] = []
    cur = ""
    for p in paras:
        if len(p) > max_len:
            if cur:
                scenes.append(cur.strip())
                cur = ""
            sents = sentences(p)
            buf = ""
            for s in sents:
                if len(buf) + len(s) > target and buf:
                    scenes.append(buf.strip())
                    buf = s
                else:
                    buf += s
            if buf.strip():
                scenes.append(buf.strip())
            continue
        if len(cur) + len(p) > target and cur:
            scenes.append(cur.strip())
            cur = p
        else:
            cur += ("\n" if cur else "") + p
    if cur.strip():
        scenes.append(cur.strip())
    # 合并过短场景
    merged: list[str] = []
    for s in scenes:
        if merged and len(merged[-1]) < 120:
            merged[-1] = merged[-1] + "\n" + s
        else:
            merged.append(s)
    return [s for s in merged if len(s) >= 40] or ([text.strip()] if text.strip() else [])


def tokenize(text: str) -> list[str]:
    text = (text or "").strip()
    if not text:
        return []
    if jieba is not None:
        raw = jieba.lcut(text)
    else:
        raw = re.findall(r"[\u4e00-\u9fa5]{1,4}|[A-Za-z0-9]+", text)
    out = []
    for t in raw:
        t = t.strip()
        if not t:
            continue
        if re.fullmatch(r"[\s\W_]+", t):
            continue
        out.append(t)
    return out


def keywords(text: str, top: int = 12) -> list[str]:
    toks = [t for t in tokenize(text) if len(t) >= 2 and t not in STOPWORDS]
    if not toks:
        toks = [t for t in tokenize(text) if t not in STOPWORDS]
    return [w for w, _ in Counter(toks).most_common(top)]


def truncate(text: str, n: int = 200) -> str:
    text = (text or "").strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def extract_realm(text: str) -> str:
    found = REALM_RE.findall(text or "")
    if not found:
        return ""
    # 返回最后一次出现的完整词
    matches = list(REALM_RE.finditer(text or ""))
    return matches[-1].group(0) if matches else ""


def realm_rank(realm: str) -> int:
    for w, r in REALM_RANK.items():
        if realm and realm.startswith(w):
            return r
    return 0


def first_sentence(text: str, default: str = "") -> str:
    s = sentences(text)
    return s[0] if s else default


def normalize_space(text: str) -> str:
    return re.sub(r"[ \t]+", " ", (text or "")).strip()
