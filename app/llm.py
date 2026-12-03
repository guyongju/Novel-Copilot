from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

import httpx

from .config import settings
from .text import tokenize


class LLMUnavailable(RuntimeError):
    pass


def _headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.siliconflow_api_key}",
        "Content-Type": "application/json",
    }


def available() -> bool:
    return bool(settings.llm_enabled)


def mode() -> str:
    return "siliconflow" if available() else "mock"


# ------------------------------------------------------------------ chat
def chat(
    messages: list[dict],
    model: str | None = None,
    temperature: float = 0.4,
    max_tokens: int | None = None,
) -> str:
    if not available():
        raise LLMUnavailable("SILICONFLOW_API_KEY 未配置，当前为 mock 模式")

    payload: dict[str, Any] = {
        "model": model or settings.llm_model,
        "messages": messages,
        "temperature": temperature,
        "stream": False,
        "enable_thinking": False,
    }
    if max_tokens:
        payload["max_tokens"] = max_tokens

    with httpx.Client(timeout=settings.request_timeout) as client:
        resp = client.post(
            f"{settings.siliconflow_base_url}/chat/completions",
            headers=_headers(),
            json=payload,
        )
        if resp.status_code >= 400 and "enable_thinking" in payload:
            # 部分模型/网关不识别该字段，去掉重试
            payload.pop("enable_thinking", None)
            resp = client.post(
                f"{settings.siliconflow_base_url}/chat/completions",
                headers=_headers(),
                json=payload,
            )
        resp.raise_for_status()
        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            return ""
        message = choices[0].get("message") or {}
        return str(message.get("content") or "")


def chat_json(
    prompt: str,
    system: str = "你是一个严谨的中文小说编辑，只输出 JSON，不要解释。",
    model: str | None = None,
    temperature: float = 0.2,
) -> dict | None:
    if not available():
        return None
    for _ in range(2):
        try:
            text = chat(
                [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
                model=model,
                temperature=temperature,
            )
            return _extract_json(text)
        except Exception:
            continue
    return None


def _extract_json(text: str) -> dict | None:
    text = (text or "").strip()
    if not text:
        return None
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        obj = json.loads(text[start : end + 1])
        return obj if isinstance(obj, dict) else None
    except ValueError:
        return None


# ------------------------------------------------------------------ embeddings
def hash_embed(text: str, dim: int = 256) -> list[float]:
    vec = [0.0] * dim
    toks = tokenize(text)
    grams = list(toks)
    han = re.sub(r"[^\u4e00-\u9fa5]", "", text or "")
    grams += [han[i : i + 2] for i in range(max(0, len(han) - 1))]
    if not grams:
        grams = ["<empty>"]
    for g in grams:
        h = hashlib.md5(g.encode("utf-8")).digest()
        idx = int.from_bytes(h[:4], "little") % dim
        sign = 1.0 if h[4] % 2 == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [round(x / norm, 6) for x in vec]


def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    if not available():
        return [hash_embed(t) for t in texts]
    out: list[list[float]] = []
    with httpx.Client(timeout=settings.request_timeout) as client:
        for i in range(0, len(texts), 16):
            batch = texts[i : i + 16]
            try:
                resp = client.post(
                    f"{settings.siliconflow_base_url}/embeddings",
                    headers=_headers(),
                    json={"model": settings.embed_model, "input": batch},
                )
                resp.raise_for_status()
                data = resp.json().get("data", [])
                data = sorted(data, key=lambda x: x.get("index", 0))
                if len(data) != len(batch):
                    raise ValueError("embedding size mismatch")
                out.extend([list(map(float, d.get("embedding", []))) for d in data])
            except Exception:
                out.extend([hash_embed(t) for t in batch])
    return out


def embed_text(text: str) -> list[float]:
    return embed_texts([text])[0]


# ------------------------------------------------------------------ rerank
def rerank_scores(query: str, docs: list[str]) -> list[float]:
    if not docs:
        return []
    if available():
        try:
            with httpx.Client(timeout=settings.request_timeout) as client:
                resp = client.post(
                    f"{settings.siliconflow_base_url}/rerank",
                    headers=_headers(),
                    json={
                        "model": settings.rerank_model,
                        "query": query,
                        "documents": docs,
                        "top_n": len(docs),
                        "return_documents": False,
                    },
                )
                resp.raise_for_status()
                results = resp.json().get("results", [])
                scores = [0.0] * len(docs)
                for r in results:
                    idx = int(r.get("index", 0))
                    if 0 <= idx < len(scores):
                        scores[idx] = float(r.get("relevance_score", 0.0))
                return scores
        except Exception:
            pass
    return _lexical_scores(query, docs)


def _lexical_scores(query: str, docs: list[str]) -> list[float]:
    q = set(tokenize(query))
    if not q:
        return [0.0] * len(docs)
    out = []
    for d in docs:
        dt = set(tokenize(d))
        out.append(len(q & dt) / (math.sqrt(len(q)) * math.sqrt(max(1, len(dt))) or 1.0))
    return out


# ------------------------------------------------------------------ prompts
def summarize_chapter(title: str, text: str) -> str:
    if available():
        prompt = (
            f"章节标题：{title}\n"
            f"章节正文：\n{text[:6000]}\n\n"
            "请用 150-220 字概括本章：保留关键人物、地点、冲突、结果、埋下的伏笔。"
            "只输出摘要正文，不要解释。"
        )
        try:
            out = chat([{"role": "user", "content": prompt}], temperature=0.2)
            out = out.strip()
            if out:
                return out[:500]
        except Exception:
            pass
    from .text import first_sentence, sentences, truncate

    sents = sentences(text)
    if not sents:
        return truncate(text, 200)
    head = "".join(sents[:2])
    tail = sents[-1] if len(sents) > 2 else ""
    return truncate(head + tail, 260) or first_sentence(text, truncate(text, 200))


def answer_with_context(question: str, contexts: list[dict]) -> str:
    if not available():
        return ""
    blocks = []
    for c in contexts:
        blocks.append(f"[ch.{c.get('chapter_idx')}] {c.get('text', '')[:600]}")
    prompt = (
        "只根据下面的原文片段回答问题。如果片段中没有答案，就回答“资料中未找到”。"
        "回答要简洁，引用片段时在句末标注 [ch.章节号]。\n\n"
        f"问题：{question}\n\n原文片段：\n" + "\n\n".join(blocks)
    )
    try:
        return chat([{"role": "user", "content": prompt}], temperature=0.2).strip()
    except Exception:
        return ""
