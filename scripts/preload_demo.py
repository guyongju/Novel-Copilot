from __future__ import annotations

import httpx

BASE = "http://127.0.0.1:8000"

if __name__ == "__main__":
    demo = httpx.post(f"{BASE}/api/demo", timeout=30).json()
    book_id = demo["book"]["id"]
    if demo.get("status") == "running":
        while True:
            job = httpx.get(f"{BASE}/api/jobs/{demo['job_id']}", timeout=30).json()
            print("job:", job.get("status"), job.get("stats"))
            if job.get("status") == "done":
                break
            if job.get("status") == "error":
                raise SystemExit(job.get("error"))
            import time
            time.sleep(2)
    health = httpx.post(f"{BASE}/api/books/{book_id}/health", timeout=30).json()
    print("book_id", book_id)
    print("issues", [(i["type"], i["severity"], i["chapter_idx"]) for i in health["persisted"]])
