from __future__ import annotations

import httpx

BASE = "http://127.0.0.1:8000"

if __name__ == "__main__":
    book_id = 1
    p = httpx.post(
        f"{BASE}/api/books/{book_id}/prewrite",
        json={"chapter_idx": 7, "intent": "林轩追查玄真子死因，进入幽冥谷"},
        timeout=120,
    ).json()
    print("start:", p["status"], p["thread_id"], len(p["payload"]["drafts"]), p["payload"]["score"])
    r = httpx.post(
        f"{BASE}/api/prewrite/{p['thread_id']}/resume",
        json={"approved": True},
        timeout=60,
    ).json()
    print("resume:", r)
