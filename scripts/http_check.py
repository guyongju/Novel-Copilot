from __future__ import annotations

import httpx

BASE = "http://127.0.0.1:8000"


def main() -> None:
    demo = httpx.post(f"{BASE}/api/demo", timeout=120).json()
    book_id = demo["book"]["id"]
    print("book", book_id, demo["overview"])
    for q in ("第5章林轩什么境界？", "林轩和苏婉什么关系？", "哪些伏笔还没有回收？"):
        r = httpx.post(f"{BASE}/api/books/{book_id}/qa", json={"question": q}, timeout=30).json()
        print("\nQ:", q)
        print("A:", r["answer"])
        print("citations:", r["citations"])
    h = httpx.post(f"{BASE}/api/books/{book_id}/health", timeout=30).json()
    print("\nhealth:", [(i["type"], i["severity"], i["chapter_idx"]) for i in h["persisted"]])
    o = httpx.post(
        f"{BASE}/api/books/{book_id}/outline",
        json={
            "chapter_idx": 7,
            "title": "第7章 幽冥谷",
            "goal": "林轩进入幽冥谷，追查玄真子的死因。",
            "conflict": "血魔教的人拦住他，逼他做出选择。",
            "turn": "他从对方口中听到一个熟悉的名字。",
            "hook": "暗处的人吹灭灯火，谷口被封。",
        },
        timeout=30,
    ).json()
    print("outline id:", o["id"])
    p = httpx.post(
        f"{BASE}/api/books/{book_id}/prewrite",
        json={"chapter_idx": 7, "intent": "林轩追查玄真子死因，进入幽冥谷"},
        timeout=120,
    ).json()
    print("prewrite:", p["status"], len(p["payload"]["drafts"]), p["payload"]["score"])
    r = httpx.post(
        f"{BASE}/api/prewrite/{p['thread_id']}/resume",
        json={"approved": True},
        timeout=60,
    ).json()
    print("resume:", r)


if __name__ == "__main__":
    main()
