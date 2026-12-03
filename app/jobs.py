from __future__ import annotations

import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor

from .graphs.ingest_graph import run_ingest

_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ingest")
_JOBS: dict[str, dict] = {}
_LOCK = threading.Lock()


def start_ingest(book_id: int) -> str:
    job_id = uuid.uuid4().hex[:12]
    with _LOCK:
        _JOBS[job_id] = {
            "job_id": job_id,
            "book_id": book_id,
            "status": "running",
            "stats": {},
            "error": "",
        }

    def work() -> None:
        try:
            stats = run_ingest(book_id)
            with _LOCK:
                _JOBS[job_id].update({"status": "done", "stats": stats})
        except Exception as exc:  # pragma: no cover - defensive
            with _LOCK:
                _JOBS[job_id].update(
                    {
                        "status": "error",
                        "error": f"{type(exc).__name__}: {exc}",
                        "trace": traceback.format_exc()[-2000:],
                    }
                )

    _EXECUTOR.submit(work)
    return job_id


def get_job(job_id: str) -> dict | None:
    with _LOCK:
        job = _JOBS.get(job_id)
        return dict(job) if job else None
