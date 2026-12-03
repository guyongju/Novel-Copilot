from __future__ import annotations

import httpx

BASE = "http://127.0.0.1:8000"

if __name__ == "__main__":
    for q in ("书中角色", "宗门有哪些", "介绍一下林轩", "这本书讲什么"):
        r = httpx.post(f"{BASE}/api/books/1/qa", json={"question": q}, timeout=30).json()
        print("Q:", q)
        print("route:", r["route"])
        print("A:", r["answer"][:300])
        print()
