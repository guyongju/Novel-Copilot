from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.db import init_db  # noqa: E402
from app.graphs.ingest_graph import run_ingest  # noqa: E402
from app.services.demo import seed_demo  # noqa: E402

if __name__ == "__main__":
    init_db()
    book = seed_demo(force=True)
    stats = run_ingest(book["id"])
    print(f"book_id={book['id']} title={book['title']}")
    print("ingest stats:", stats)
