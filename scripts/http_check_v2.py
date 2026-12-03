from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import httpx

from app.services.demo import DEMO_TEXT

BASE = "http://127.0.0.1:8000"

if __name__ == "__main__":
    r = httpx.post(
        f"{BASE}/api/books/upload",
        files={"file": ("青云志上传.txt", DEMO_TEXT.encode("utf-8"), "text/plain")},
        data={"title": "", "author": "上传作者"},
        timeout=60,
    )
    print("upload:", r.status_code, r.json())
    book_id = r.json()["book"]["id"]
    ing = httpx.post(f"{BASE}/api/books/{book_id}/ingest", timeout=120).json()
    print("ingest:", ing["stats"])
    q = httpx.post(
        f"{BASE}/api/books/{book_id}/qa",
        json={"question": "书中角色"},
        timeout=30,
    ).json()
    print("qa:", q["route"], q["answer"][:200])
    p = httpx.post(
        f"{BASE}/api/books/{book_id}/prewrite",
        json={
            "chapter_idx": 7,
            "intent": "林轩进入幽冥谷",
            "constraints": {
                "words": 700,
                "outline_hint": "第一拍：林轩进入幽冥谷\n第二拍：血魔教拦住去路\n第三拍：他假意答应",
            },
        },
        timeout=120,
    ).json()
    print("prewrite:", p["status"], len(p["payload"]["drafts"]), p["payload"]["brief"]["beats"])
    resume = httpx.post(
        f"{BASE}/api/prewrite/{p['thread_id']}/resume",
        json={"approved": True},
        timeout=60,
    ).json()
    print("resume:", resume)
