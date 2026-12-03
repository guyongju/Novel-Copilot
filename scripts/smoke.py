from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DB_FILE = ROOT / "data" / "smoke.db"
os.environ["DB_PATH"] = str(DB_FILE)
os.environ["USE_MOCK"] = "1"
os.environ["PREWRITE_THRESHOLD"] = "95"  # 强制走一次 revise 循环，验证图的分支
for suffix in ("", "-wal", "-shm"):
    p = Path(str(DB_FILE) + suffix)
    if p.exists():
        p.unlink()

from fastapi.testclient import TestClient  # noqa: E402

from app.api import app  # noqa: E402
from app.services import prewrite as prewrite_service  # noqa: E402
from app.services.demo import DEMO_TEXT  # noqa: E402


def check(name: str, cond: bool, extra: str = "") -> None:
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {name}" + (f" :: {extra}" if extra else ""))
    if not cond:
        raise SystemExit(1)


def main() -> None:
    with TestClient(app) as client:
        r = client.post("/api/demo")
        check("POST /api/demo", r.status_code == 200, str(r.status_code))
        data = r.json()
        book_id = data["book"]["id"]
        check("demo ingest chapters", data["stats"].get("chapters", 0) >= 6, str(data["stats"]))

        r = client.get(f"/api/books/{book_id}/entities")
        entities = r.json()
        names = {e["name"] for e in entities}
        check("entities extracted", "林轩" in names and "苏婉" in names, str(sorted(names)))

        r = client.post(f"/api/books/{book_id}/qa", json={"question": "第5章林轩什么境界？"})
        qa = r.json()
        check("fact QA", "元婴" in qa["answer"], qa["answer"])

        r = client.post(f"/api/books/{book_id}/qa", json={"question": "林轩和苏婉什么关系？"})
        qa = r.json()
        check("relation QA", "师妹" in qa["answer"], qa["answer"])

        r = client.post(f"/api/books/{book_id}/qa", json={"question": "书中角色"})
        qa = r.json()
        check("broad QA", "林轩" in qa["answer"] and "角色" in qa["answer"], qa["answer"])

        r = client.post(f"/api/books/{book_id}/qa", json={"question": "宗门有哪些"})
        qa = r.json()
        check("faction QA", "青云宗" in qa["answer"], qa["answer"])

        r = client.post(f"/api/books/{book_id}/qa", json={"question": "介绍一下林轩"})
        qa = r.json()
        check("identity QA", "林轩" in qa["answer"], qa["answer"])

        r = client.post(f"/api/books/{book_id}/qa", json={"question": "这本书讲什么"})
        qa = r.json()
        check("overview QA", "青云志" in qa["answer"] or "章" in qa["answer"], qa["answer"])

        r = client.post(f"/api/books/{book_id}/qa", json={"question": "哪些伏笔还没有回收？"})
        qa = r.json()
        check("aggregate QA", "伏笔" in qa["answer"], qa["answer"])

        r = client.post(f"/api/books/{book_id}/health")
        health = r.json()
        types = {i["type"] for i in health["persisted"]}
        check(
            "health rules",
            {"dead_reappear", "realm_regression", "thread_overdue"} <= types,
            str(sorted(types)),
        )

        r = client.post(
            f"/api/books/{book_id}/outline",
            json={
                "chapter_idx": 7,
                "title": "第7章 幽冥谷",
                "goal": "林轩进入幽冥谷，追查玄真子的死因。",
                "conflict": "血魔教的人拦住他，逼他做出选择。",
                "turn": "他从对方口中听到一个熟悉的名字。",
                "hook": "暗处的人吹灭灯火，谷口被封。",
            },
        )
        check("outline create", r.status_code == 200, str(r.status_code))

        r = client.post(
            f"/api/books/{book_id}/prewrite",
            json={"chapter_idx": 7, "intent": "林轩追查玄真子死因，进入幽冥谷"},
        )
        pre = r.json()
        check("prewrite start", pre.get("status") == "awaiting_review", str(pre.get("status")))
        payload = pre.get("payload") or {}
        check("prewrite drafts", len(payload.get("drafts") or []) >= 1, str(len(payload.get("drafts") or [])))
        thread_id = pre["thread_id"]

        r = client.post(f"/api/prewrite/{thread_id}/resume", json={"approved": True})
        resumed = r.json()
        check("prewrite resume", resumed.get("status") == "approved", str(resumed))
        check("draft persisted", int(resumed.get("final_draft_id") or 0) > 0, str(resumed))

        r = client.get(f"/api/books/{book_id}/drafts")
        drafts = r.json()
        check("drafts list", len(drafts) >= 1 and drafts[0]["status"] == "approved", str(len(drafts)))

        r = client.post(
            "/api/agent/run",
            json={"task": "qa", "book_id": book_id, "payload": {"question": "第5章林轩什么境界？"}},
        )
        agent = r.json()
        check("supervisor graph", "元婴" in (agent.get("answer") or ""), str(agent))

        # 上传 txt
        r = client.post(
            "/api/books/upload",
            files={"file": ("demo_upload.txt", DEMO_TEXT.encode("utf-8"), "text/plain")},
            data={"title": "上传测试", "author": "测试"},
        )
        uploaded = r.json()
        check("upload txt", r.status_code == 200 and uploaded.get("chapters", 0) >= 6, str(r.status_code))

        # 大纲提示直接进入 brief（不依赖节拍卡）
        brief = prewrite_service.build_brief(
            book_id,
            9,
            "推进主线",
            {"outline_hint": "第一拍：林轩进入幽冥谷\n第二拍：血魔教拦住去路\n第三拍：他假意答应"},
        )
        check("outline hint beats", len(brief.get("beats") or []) >= 3, str(brief.get("beats")))

    print("\nALL SMOKE TESTS PASSED")


if __name__ == "__main__":
    main()
